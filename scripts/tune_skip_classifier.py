"""Tune OPT_SKIP_CLASSIFIER_WHEN_CONFIDENT on the DEV split only (never on reporting items).

    uv run --project apps/api python scripts/tune_skip_classifier.py \
        --embedding-provider gemini --embedding-model gemini-embedding-001

For each dev item of evaluation/configs/f2_split.json it computes the hybrid ranking (Neo4j
full-text + description embeddings; no language model), then searches a grid of
(min_similarity, min_margin) for the pair that skips the classifier on the most dev items while
making no wrong decision on any of them (a skip is wrong when its concept is not a gold concept,
or when the item is off-topic). Ties go to the stricter pair. Writes
evaluation/reports/<date>-skip-tuning/{raw/dev_rankings.jsonl, grid.json, manifest.json} and prints
the env lines to set. The thresholds only apply to the embedding model they were tuned on.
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

from evaluation.ragas_eval import override_providers  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.graph.driver import create_driver  # noqa: E402
from app.graph.memory import InMemoryGraph  # noqa: E402
from app.graph.repository import GraphRepository  # noqa: E402
from app.llm.embeddings import get_embedding_provider  # noqa: E402
from app.tutor.catalogue import CatalogueCache  # noqa: E402
from app.tutor.hybrid import HybridRanking, SkipThresholds, hybrid_rank  # noqa: E402

SPLIT = REPO / "evaluation" / "configs" / "f2_split.json"
TESTSET = REPO / "data" / "subjects" / "dsa" / "eval" / "testset.jsonl"
REPORTS = REPO / "evaluation" / "reports"
SIMILARITIES = [round(0.40 + 0.01 * i, 2) for i in range(56)]  # 0.40 .. 0.95
MARGINS = [round(0.005 * i, 3) for i in range(41)]  # 0.000 .. 0.200


def evaluate(rows: list[dict[str, Any]], t: SkipThresholds, model: str) -> dict[str, Any]:
    skipped = wrong = 0
    for r in rows:
        ranking = HybridRanking(
            fulltext=[tuple(x) for x in r["fulltext"]],  # type: ignore[misc]
            embedding=[tuple(x) for x in r["embedding"]],  # type: ignore[misc]
        )
        top = t.decisive(ranking, model)
        if top is None:
            continue
        skipped += 1
        if r["category"] == "off_topic" or top not in r["gold_concepts"]:
            wrong += 1
    return {"skipped": skipped, "wrong": wrong}


def choose(rows: list[dict[str, Any]], model: str) -> tuple[dict[str, Any] | None, list[Any]]:
    grid = []
    best: dict[str, Any] | None = None
    for sim in SIMILARITIES:
        for margin in MARGINS:
            res = evaluate(rows, SkipThresholds(sim, margin, model), model)
            entry = {"min_similarity": sim, "min_margin": margin, **res}
            grid.append(entry)
            if res["wrong"] or not res["skipped"]:
                continue
            key = (res["skipped"], sim, margin)  # most skips; then the stricter pair
            if best is None or key > (best["skipped"], best["min_similarity"], best["min_margin"]):
                best = entry
    return best, grid


async def run(args: argparse.Namespace) -> int:
    settings = override_providers(Settings(), args)
    embedder = get_embedding_provider(settings)
    model = f"{embedder.name}:{embedder.model}"
    split = json.loads(SPLIT.read_text(encoding="utf-8"))
    items = {
        i["id"]: i
        for i in (json.loads(x) for x in TESTSET.read_text("utf-8").splitlines() if x.strip())
    }
    driver = None
    if args.offline:
        graph: Any = InMemoryGraph.from_subject("dsa")
    else:
        driver = create_driver(settings)
        graph = GraphRepository(driver)
    try:
        catalogue = await CatalogueCache().get(graph, "dsa")
        rows = []
        for item_id in split["dev"]:
            item = items[item_id]
            r = await hybrid_rank(
                query=item["question"], catalogue=catalogue, repo=graph, embedder=embedder, k=5
            )
            rows.append({
                "item_id": item_id, "category": item["category"],
                "gold_concepts": item["gold_concepts"],
                "fulltext": r.fulltext, "embedding": r.embedding,
                "embedding_failed": r.embedding_failed,
            })  # fmt: skip
    finally:
        if driver is not None:
            await driver.close()
        await embedder.aclose()
    if any(r["embedding_failed"] for r in rows):
        print("ERROR: embedding search failed for some dev items; nothing tuned")
        return 2
    best, grid = choose(rows, model)
    run_id = args.run_id or f"{dt.date.today():%Y%m%d}-skip-tuning"
    out = REPORTS / run_id
    (out / "raw").mkdir(parents=True, exist_ok=True)
    (out / "raw" / "dev_rankings.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )
    (out / "grid.json").write_text(json.dumps(grid) + "\n", encoding="utf-8")
    manifest = {
        "run_id": run_id,
        "kind": "skip_classifier_tuning",
        "date": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "embeddings": model,
        "items": "dev split only",
        "dev_items": len(rows),
        "rule": "most skips with zero wrong skips on dev; ties to the stricter thresholds",
        "chosen": best,
        "language_model_calls": 0,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    if best is None:
        print("no threshold pair skips any dev item without a mistake: leave the option off")
        return 1
    print(f"chosen on {len(rows)} dev items: {best}")
    print(f"SKIP_CLASSIFIER_MIN_SIMILARITY={best['min_similarity']}")
    print(f"SKIP_CLASSIFIER_MIN_MARGIN={best['min_margin']}")
    print(f"SKIP_CLASSIFIER_EMBEDDING_MODEL={model}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--embedding-provider", choices=("fake", "gemini", "ollama"))
    p.add_argument("--embedding-model")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--run-id")
    args = p.parse_args()
    args.provider = args.model = args.judge_provider = args.judge_model = None
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
