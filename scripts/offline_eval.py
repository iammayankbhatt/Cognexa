"""Offline F2 flag evaluation: no LLM calls (evaluation/offline_eval.py explains what is measured).

    uv run --project apps/api python scripts/offline_eval.py --from 20261212-tp-baseline-g1 \
        --label intent-budget --opt opt_intent_budget=true

Holds the source run's real classifications fixed and recomputes retrieval, prompt sizes, shortlist
recall and skip decisions under the baseline options and under the candidate options (--opt).
Embeddings for the hybrid ranking come from the replay store (evaluation/replay); with
--embeddings record, missing ones are fetched from the embedding provider and saved.

Writes evaluation/reports/<date>-offline-<label>/: raw/items.jsonl (both computations per item),
manifest.json, summary.json. These are offline estimates, labelled as such: concept accuracy is
the source's except for items the skip flag decides.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evaluation.offline_eval import (  # noqa: E402
    calibration_from,
    estimate_error,
    evaluate_item,
    summarise,
)
from evaluation.ragas_eval import override_providers  # noqa: E402
from evaluation.replay import ReplayEmbeddings, ReplayStore  # noqa: E402
from evaluation.token_stats import latest_items  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.graph.driver import create_driver  # noqa: E402
from app.graph.memory import InMemoryGraph  # noqa: E402
from app.graph.repository import GraphRepository  # noqa: E402
from app.llm.embeddings import get_embedding_provider  # noqa: E402
from app.llm.types import Message  # noqa: E402
from app.tutor.catalogue import CatalogueCache  # noqa: E402
from app.tutor.options import TutorOptions  # noqa: E402

REPORTS = REPO / "evaluation" / "reports"
REPLAY = REPO / "evaluation" / "replay"
# options whose effect on quality is fully determined without a model: the classifier prompt
# does not change, or (skip) the classifier is not called for the items it decides
OFFLINE_DECIDED = {
    "opt_intent_budget",
    "intent_budgets",
    "opt_skip_classifier_when_confident",
    "skip_min_similarity",
    "skip_min_margin",
    "skip_embedding_model",
}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def load_token_profile() -> Any:
    import importlib.util

    spec = importlib.util.spec_from_file_location("token_profile", REPO / "scripts" /
                                                  "token_profile.py")  # fmt: skip
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def changed(base: TutorOptions, cand: TutorOptions) -> list[str]:
    a, b = base.as_dict(), cand.as_dict()
    return sorted(k for k in a if a[k] != b[k])


async def run(args: argparse.Namespace) -> int:
    src_dir = REPORTS / args.source
    src_manifest = json.loads((src_dir / "manifest.json").read_text(encoding="utf-8"))
    src_items = [r for r in latest_items(read_jsonl(src_dir / "raw" / "items.jsonl")).values()
                 if not r.get("error")]  # fmt: skip
    src_calls = read_jsonl(src_dir / "raw" / "calls.jsonl")
    run_id = args.run_id or f"{dt.date.today():%Y%m%d}-offline-{args.label}"
    out_dir = REPORTS / run_id
    if (out_dir / "manifest.json").exists():
        print(f"{out_dir} exists")
        return 1
    (out_dir / "raw").mkdir(parents=True, exist_ok=True)

    tp = load_token_profile()
    emb = str(src_manifest["models"]["embeddings"]).split(" ")[0]
    emb_provider, _, emb_model = emb.partition(":")
    ns = argparse.Namespace(
        provider=None, model=None, judge_provider=None, judge_model=None,
        embedding_provider=args.embedding_provider or emb_provider,
        embedding_model=args.embedding_model or emb_model,
    )  # fmt: skip
    settings = override_providers(Settings(), ns)
    defaults = TutorOptions.from_settings(settings)
    base = tp.parse_opts(defaults, [], True)
    cand = tp.parse_opts(defaults, args.opt or [], True)
    diff = changed(base, cand)
    embedder: Any = None
    if args.embeddings != "none":
        store = ReplayStore(REPLAY, run_id)
        mode = "record" if args.embeddings == "record" else "replay-only"
        embedder = ReplayEmbeddings(get_embedding_provider(settings), store, mode)
    driver = None
    if args.offline:
        graph: Any = InMemoryGraph.from_subject("dsa")
        source = "offline in-memory graph"
    else:
        driver = create_driver(settings)
        graph = GraphRepository(driver)
        source = "dev Neo4j"
    gen = str(src_manifest["models"]["generator"])
    cal = calibration_from(src_calls)
    schema_message = gen.startswith("groq:")
    order = [str(r["item_id"]) for r in src_items]
    by_id = {str(r["item_id"]): r for r in src_items}
    rows: list[dict[str, Any]] = []
    try:
        catalogue = await CatalogueCache().get(graph, "dsa")
        for r in src_items:
            history: list[Message] = []
            if args.history_turns:
                pos = order.index(str(r["item_id"]))
                for k in range(args.history_turns, 0, -1):
                    prev = by_id[order[(pos - k) % len(order)]]
                    history += [Message("user", str(prev["question"])),
                                Message("assistant", str(prev.get("answer") or ""))]  # fmt: skip
            common: dict[str, Any] = {
                "graph": graph,
                "catalogue": catalogue,
                "context_budget": settings.context_token_budget,
                "embedder": embedder,
                "history": history,
                "cal": cal,
                "schema_message": schema_message,
            }
            b = await evaluate_item(r, options=base, **common)
            c = await evaluate_item(r, options=cand, **common)
            rows.append({"item_id": r["item_id"], "baseline": b, "candidate": c})
    finally:
        if driver is not None:
            await driver.close()
        if embedder is not None:
            await embedder.aclose()

    with (out_dir / "raw" / "items.jsonl").open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    sb = summarise([x["baseline"] for x in rows])
    sc = summarise([x["candidate"] for x in rows])
    offline_decided = bool(diff) and set(diff) <= OFFLINE_DECIDED

    def delta_pp(name: str) -> float | None:
        if sb[name] is None or sc[name] is None:
            return None
        return round((sc[name] - sb[name]) * 100, 2)

    summary = {
        "baseline": sb,
        "candidate": sc,
        "delta_pp": {n: delta_pp(n) for n in ("concept_accuracy@1", "prerequisite_hit_rate")},
        "quality_decided_offline": offline_decided,
        "estimate_error_baseline_vs_reported": estimate_error(
            [x["baseline"] for x in rows], src_calls
        ),
    }
    if offline_decided:
        ok = all(v is not None and v >= -args.tolerance_pp - 1e-9
                 for v in summary["delta_pp"].values())  # fmt: skip
        summary["acceptance"] = {"accepted": ok, "tolerance_pp": args.tolerance_pp}
    else:
        summary["acceptance"] = {
            "accepted": None,
            "note": "the classifier prompt changes: concept accuracy needs real classifier calls",
        }
    manifest = {
        "run_id": run_id,
        "kind": "offline_eval",
        "date": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "git_sha": tp.git_sha(),
        "llm_calls": 0,
        "source_run": args.source,
        "source_models": src_manifest.get("models"),
        "source_git_sha": src_manifest.get("git_sha"),
        "graph": source,
        "items": len(rows),
        "options_baseline": base.as_dict(),
        "options_candidate": cand.as_dict(),
        "changed_options": diff,
        "context_token_budget": settings.context_token_budget,
        "history_turns": args.history_turns,
        "token_estimate": {
            "fit_on_source_reported_counts": cal is not None,
            "calibration": None if cal is None else cal.__dict__,
            "schema_message_counted": schema_message,
        },
        "embeddings": {
            "mode": args.embeddings,
            "model": None if embedder is None else f"{embedder.name}:{embedder.model}",
            "reused": getattr(embedder, "reused", 0),
            "fetched": getattr(embedder, "embedded", 0),
            "missing": getattr(embedder, "misses", 0),
        },
        "label": "offline estimate: classifications held fixed from the source run",
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {tp.rel(out_dir)}: changed {diff}; "
          f"prompt tokens/turn {sb['prompt_tokens_est_total_mean']} -> "
          f"{sc['prompt_tokens_est_total_mean']}; PHR {sb['prerequisite_hit_rate']} -> "
          f"{sc['prerequisite_hit_rate']}")  # fmt: skip
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--from", dest="source", required=True, help="source token-profile run id")
    p.add_argument("--label", default="flag")
    p.add_argument("--run-id")
    p.add_argument("--opt", action="append", help="candidate option=value (repeatable)")
    p.add_argument("--history-turns", type=int, default=0)
    p.add_argument("--embeddings", choices=("replay", "record", "none"), default="replay")
    p.add_argument("--embedding-provider", choices=("fake", "gemini", "ollama"))
    p.add_argument("--embedding-model")
    p.add_argument("--offline", action="store_true", help="in-memory graph instead of Neo4j")
    p.add_argument("--tolerance-pp", type=float, default=2.0)
    return asyncio.run(run(p.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
