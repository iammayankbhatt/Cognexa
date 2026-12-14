"""Stage 3: RAGAs-style judging of finished G-0 / G-1 / G-2 runs with a DIFFERENT local judge model.

    uv run --project apps/api --group eval python scripts/eval_judge.py \
        --config evaluation/configs/judge.yaml [--resume] [--limit N] [--deadline ISO]

Judged metrics (secondary; the judge is a weak 3B model, a threat to validity): faithfulness
(G-1 and G-2 only: G-0 has no context to be faithful to), answer relevancy and answer
correctness (against the test set's reference answer). One record per (item, run) is appended to
raw/judge.jsonl as soon as it is scored, so --resume repeats nothing. Items are visited in the
committed `judge_order` (the 27 headline items first, then the seeded stratified order) and the
three runs of an item are judged together, so the judged set is always a prefix of that order and
every judged item has all three conditions. The deadline (time budget) stops the loop between
items; items not judged are reported as "not run, time budget". Nothing here reads a result before
choosing what to judge.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import hashlib
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[1]
for _p in (REPO, REPO / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import token_profile as tp  # noqa: E402
from evaluation import cost_cap  # noqa: E402
from evaluation.call_guard import GuardedLLM  # noqa: E402
from evaluation.call_log import LoggedLLM  # noqa: E402
from evaluation import judge_metrics as jm  # noqa: E402
from evaluation.replay import ReplayProvider, ReplayStore  # noqa: E402
from evaluation.token_stats import latest_items  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.graph.memory import InMemoryGraph  # noqa: E402
from app.llm.embeddings import get_embedding_provider  # noqa: E402
from app.llm.registry import build_judge_router, router_for  # noqa: E402

REPORTS = REPO / "evaluation" / "reports"
METRIC_NAMES = ("faithfulness", "answer_relevancy", "answer_correctness")


async def score_one(record: dict[str, Any], texts: list[str], reference: str, llm: Any,
                    emb: Any, with_faithfulness: bool) -> dict[str, float | None]:  # fmt: skip
    """Scores of one answer (evaluation/judge_metrics.py); a metric whose judge output is unusable
    is None and counted, never replaced."""
    out: dict[str, float | None] = {}
    answer = record["answer"]
    jobs: dict[str, Any] = {
        "answer_relevancy": lambda: jm.answer_relevancy(record["question"], answer, llm, emb),
        "answer_correctness": lambda: jm.answer_correctness(answer, reference, llm, emb),
    }
    if with_faithfulness:
        jobs = {"faithfulness": lambda: jm.faithfulness(answer, texts, llm), **jobs}
    for name, job in jobs.items():
        try:
            out[name] = await job()
        except Exception as e:  # noqa: BLE001 - one unusable judge reply must not stop the stage
            out[name] = None
            out.setdefault("errors", []).append(f"{name}: {type(e).__name__}: {str(e)[:120]}")  # type: ignore[arg-type]
    return out


async def main_async(args: argparse.Namespace) -> int:
    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    run_id = cfg["run_id"] + ("-dry" if args.dry_run else "")
    run_dir = REPORTS / run_id
    raw = run_dir / "raw"
    manifest_path = run_dir / "manifest.json"
    if manifest_path.exists() and not args.resume:
        print(f"{tp.rel(run_dir)} exists: use --resume to continue it")
        return 1
    raw.mkdir(parents=True, exist_ok=True)
    jp, ep = cfg["judge"], cfg["judge_embeddings"]
    ns = argparse.Namespace(provider=None, model=None, judge_provider=jp["provider"],
                            judge_model=jp["model"], embedding_provider=ep["provider"],
                            embedding_model=ep["model"])  # fmt: skip
    settings = tp.override_providers(Settings(), ns).model_copy(update=tp.ROUTER_PATIENCE)
    thinking = jp.get("thinking_level")
    if thinking:  # provider parameter only (Gemini); prompts and token limits are untouched
        settings = settings.model_copy(update={"gemini_thinking_level": thinking})
    router = build_judge_router(settings)
    judge = f"{router.providers[0].name}:{router.providers[0].model}"
    replay = cfg.get("replay", "none")
    if replay == "all":
        store = ReplayStore(tp.REPLAY, run_id)
        router = router_for([ReplayProvider(p, store, "record") for p in router.providers], settings)
    logged = LoggedLLM(router, raw / "calls.jsonl")
    llm: Any = GuardedLLM(logged, raw / "stalls.jsonl")
    embedder: Any = get_embedding_provider(settings)
    emb = embedder
    cap_cfg = cfg.get("cost_cap")
    need = cfg.get("requires_complete")
    if need:  # e.g. the rest of the items only after a valid headline run
        need_m = REPORTS / need / "manifest.json"
        st = json.loads(need_m.read_text(encoding="utf-8")).get("status") if need_m.exists() else None
        if st != "complete":
            print(f"not started: {need} is '{st}', not complete (requires_complete)")
            return 3

    # `runs` is a list of run ids, or {condition: [run ids]} when one condition's items are split
    # over several runs (e.g. the 55-item run plus its 30-item extension); a group's items merge.
    groups: dict[str, list[str]] = (
        {r: [r] for r in cfg["runs"]} if isinstance(cfg["runs"], list) else dict(cfg["runs"])
    )
    gens: dict[str, str] = {}
    run_items: dict[str, dict[str, dict[str, Any]]] = {}
    item_run: dict[tuple[str, str], str] = {}
    for g, rids in groups.items():
        run_items[g] = {}
        for rid in rids:
            if not (REPORTS / rid / "manifest.json").exists():
                continue
            man = json.loads((REPORTS / rid / "manifest.json").read_text(encoding="utf-8"))
            gens[rid] = (man["models"]["generator"] or "")
            if gens[rid] == judge:
                print(f"ERROR: the judge ({judge}) is the generator of {rid}; use a different model.")
                return 2
            rows = latest_items(tp.read_jsonl(REPORTS / rid / "raw" / "items.jsonl"))
            for k, v in rows.items():
                if not v.get("error"):
                    run_items[g][k] = dict(v)
                    item_run[(g, k)] = rid
    order = json.loads((REPO / "evaluation/configs/items" / f"{cfg['order']}.json").read_text("utf-8"))["ids"]
    order = [i for i in order if all(i in run_items[g] for g in groups)]
    if args.limit:
        order = order[: args.limit]

    mem = InMemoryGraph.from_subject("dsa")
    chunk_text = {c.id: f"{c.heading}\n{c.text}".strip() for cs in mem.chunks.values() for c in cs}
    refs = {i["id"]: i.get("reference_answer", "") for i in tp.load_testset()}

    manifest: dict[str, Any] = {
        "run_id": run_id, "kind": "ragas_judge", "started": tp.now_iso(), "git_sha": tp.git_sha(),
        "config_file": tp.rel(args.config),
        "config_sha256": hashlib.sha256(args.config.read_bytes()).hexdigest(),
        "pipeline_check_only": any(p.name == "fake" for p in llm.providers) or args.dry_run,
        "judge": judge, "judge_embeddings": f"{embedder.name}:{embedder.model} (dim {embedder.dim})",
        "judged_runs": {r: {"generator": g} for r, g in gens.items()},
        "run_groups": groups, "thinking_level": thinking or "provider default",
        "replay": replay, "cost_cap": cap_cfg,
        "metrics": list(METRIC_NAMES), "temperature": 0.0, "max_tokens": jm.MAX_TOKENS, "seed": None,
        "implementation": "evaluation/judge_metrics.py: RAGAs-style single-call versions (ragas.evaluate hung with a local judge, see that module)",
        "order": cfg["order"], "items_available": len(order),
        "threat_to_validity": cfg.get("threat_to_validity") or (
            "weak judge: a 3B local model scores answers written by a 3B local model; scores are "
            "secondary and noisy"),
        "faithfulness_note": "not computed for G-0 (no retrieved context)",
        "budget_hours": cfg.get("budget_hours"),
    }  # fmt: skip
    if manifest_path.exists():
        prev = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["started"] = prev.get("started", manifest["started"])
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    out_path = raw / "judge.jsonl"
    done = {(r["item_id"], r.get("group", r["run"])) for r in tp.read_jsonl(out_path)}
    cap_stop = False
    deadline = dt.datetime.fromisoformat(args.deadline) if args.deadline else None
    started = time.monotonic()
    try:
        with out_path.open("a", encoding="utf-8") as out:
            for n, iid in enumerate(order, 1):
                if deadline and dt.datetime.now(dt.UTC) >= deadline:
                    print("  time budget reached: stopping", flush=True)
                    break
                if cap_cfg and cost_cap.status(REPORTS, cap_cfg)["reached"]:
                    print(f"  spending cap reached: stopping ({cost_cap.status(REPORTS, cap_cfg)})", flush=True)
                    cap_stop = True
                    break
                for g in groups:
                    if (iid, g) in done:
                        continue
                    rid = item_run[(g, iid)]
                    rec = run_items[g][iid]
                    is_g0 = rec.get("condition") == "G-0"
                    ids = [c["id"] for c in rec.get("contexts") or []]
                    texts = [chunk_text[i] for i in ids if i in chunk_text]
                    t0 = time.monotonic()
                    row: dict[str, Any] = {"item_id": iid, "run": rid, "group": g,
                                           "condition": rec.get("condition"),
                                           "category": rec["category"], "judge": judge}  # fmt: skip
                    logged.ctx = {"item_id": iid, "run": rid, "group": g}
                    row.update(await score_one(rec, texts, refs.get(iid, ""), llm, emb, not is_g0))
                    row["seconds"] = round(time.monotonic() - t0, 1)
                    out.write(json.dumps(row) + "\n")
                    out.flush()
                print(f"  item {n}/{len(order)} ({iid})  elapsed {(time.monotonic() - started) / 60:.0f} min",
                      flush=True)  # fmt: skip
    finally:
        for p in llm.providers:
            await p.aclose()
        await embedder.aclose()

    rows = tp.read_jsonl(out_path)
    seen = {(y["item_id"], y.get("group", y["run"])) for y in rows}
    judged_items = sorted({r["item_id"] for r in rows if all((r["item_id"], x) in seen for x in groups)})
    scored = sum(1 for r in rows if any(r.get(m) is not None for m in METRIC_NAMES))
    manifest.update(
        finished=tp.now_iso(), records=len(rows), items_judged=len(judged_items),
        items_not_run_time_budget=len(order) - len(judged_items),
        errors=sum(1 for r in rows if r.get("errors")),
        null_scores={m: sum(1 for r in rows if r.get(m) is None and m in r) for m in METRIC_NAMES},
        seconds_total=round(sum(float(r.get("seconds") or 0) for r in rows)),
        records_scored=scored,
        # BUG-081: a run whose judge never answered is failed, not complete
        status="failed: no scorable judge reply" if rows and scored == 0 else (
            "partial: spending cap" if cap_stop else (
                "complete" if len(judged_items) == len(order) else "partial: some items not judged")),
    )  # fmt: skip
    if cfg.get("require_all_scores"):  # check runs: every applicable metric must have a number
        missing = [
            f"{r['item_id']}/{r.get('group', r['run'])}/{m}"
            for r in rows for m in METRIC_NAMES
            if m in r and r.get(m) is None
        ]  # fmt: skip
        manifest["missing_scores"] = missing
        if missing or not rows:
            manifest["status"] = f"failed: {len(missing)} score(s) missing"
    if cap_cfg:
        manifest["cost"] = {**cost_cap.status(REPORTS, cap_cfg), "pricing": cap_cfg,
                            "this_run": cost_cap.status(REPORTS, {**cap_cfg, "group": run_id})}  # fmt: skip
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("records", "items_judged", "errors", "null_scores", "seconds_total")}))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--deadline", help="ISO time with offset after which no new item is started")
    ap.add_argument("--dry-run", action="store_true")
    return asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
