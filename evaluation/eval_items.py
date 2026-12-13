"""Item sets for the F5 matrix (Finish Mode), made once, with a recorded seed, before any run.

- headline: the 27 `unnamed_prerequisite` items (the research's headline set).
- others_order: the 58 remaining items in a seeded, category-stratified order: each category is
  shuffled with the seed and the categories are interleaved by relative position, so EVERY prefix
  of the order is close to proportional by category. Any subset below is a prefix of this order,
  decided here and never after seeing results.
- ablation (G-3, G-4, G-5): headline + the first 23 of others_order (50 items).
- groq55 (Part D plan): headline + the first 28 of others_order (55 items); it contains `ablation`.
- judge_order: headline first, then others_order; the judge stage stops when its time budget ends,
  so the judged set is always a prefix of this order.

    uv run --project apps/api python evaluation/eval_items.py --write
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TESTSET = REPO / "data" / "subjects" / "dsa" / "eval" / "testset.jsonl"
OUT = REPO / "evaluation" / "configs" / "items"
SEED = 2026
ABLATION_EXTRA = 23
GROQ_EXTRA = 28
HEADLINE_CATEGORY = "unnamed_prerequisite"


def load(path: Path = TESTSET) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def build(items: list[dict[str, Any]], seed: int = SEED) -> dict[str, Any]:
    headline = [i["id"] for i in items if i["category"] == HEADLINE_CATEGORY]
    rest = [i for i in items if i["category"] != HEADLINE_CATEGORY]
    rng = random.Random(seed)
    cats: dict[str, list[str]] = {}
    for i in rest:
        cats.setdefault(i["category"], []).append(i["id"])
    keyed: list[tuple[float, str, str]] = []
    for cat in sorted(cats):
        ids = sorted(cats[cat])
        rng.shuffle(ids)
        for pos, iid in enumerate(ids):
            keyed.append(((pos + 0.5) / len(ids), cat, iid))
    keyed.sort()
    order = [iid for _, _, iid in keyed]
    by_id = {i["id"]: i["category"] for i in items}

    def counts(ids: list[str]) -> dict[str, int]:
        out: dict[str, int] = {}
        for x in ids:
            out[by_id[x]] = out.get(by_id[x], 0) + 1
        return dict(sorted(out.items()))

    sets = {
        "headline27": headline,
        "ablation50": headline + order[:ABLATION_EXTRA],
        "groq55": headline + order[:GROQ_EXTRA],
        "judge_order": headline + order,
    }
    return {
        "seed": SEED,
        "method": __doc__.split("\n\n")[0],
        "testset": str(TESTSET.relative_to(REPO)),
        "others_order": order,
        "category_counts": {k: counts(v) for k, v in sets.items()}
        | {"others_order": counts(order)},
        "sets": sets,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    spec = build(load())
    if args.write:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "item_sets.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
        for name, ids in spec["sets"].items():
            (OUT / f"{name}.json").write_text(
                json.dumps({"seed": SEED, "ids": ids, "n": len(ids)}, indent=2) + "\n",
                encoding="utf-8",
            )
    print(json.dumps({"counts": spec["category_counts"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
