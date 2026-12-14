"""Retrieval error analysis (no API calls): why G-2 misses acc@1 where G-1 hits it.

    uv run --project apps/api --group eval python evaluation/error_analysis.py

For every item where G-2's acc@1 is 0 and G-1's is 1 (same provider, same item), the cause is read
from G-2's raw record and assigned to the first rule that applies, in this order:

1. off_topic_handling: G-2 treated an on-topic question as off-topic (declined, nothing matched).
2. shortlist: the LLM classifier ran on a catalogue shortlist that did not contain any gold concept.
3. prerequisite_instead_of_asked: G-2's top concept is a prerequisite (direct or indirect, from
   data/subjects/dsa/concepts.yaml) of a gold concept, or is one of the item's gold prerequisites.
4. classifier_choice_wrong: some other concept ranked first although a gold concept was available
   (in the shortlist, or no shortlist); split by path: `llm` (the LLM classifier chose) or
   `hybrid` (the confident-embedding skip took the top embedding match without the LLM).
5. other.

Writes evaluation/reports/20261214-error-analysis/{results.json,README.md}. Reads only raw files.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evaluation import metrics  # noqa: E402
from evaluation.matrix_report import md_table, read_jsonl  # noqa: E402
from evaluation.token_stats import latest_items  # noqa: E402

REPORTS = REPO / "evaluation" / "reports"
OUT = REPORTS / "20261214-error-analysis"
CAUSES = ("off_topic_handling", "shortlist", "prerequisite_instead_of_asked",
          "classifier_choice_wrong", "other")  # fmt: skip
# Gemini G-1/G-2 cover the 55-item set in the main runs plus, once run, the remaining 30 items.
PAIRS = {
    "local qwen2.5:3b": (["20261213-g1-r1"], ["20261213-g2-r1"]),
    "Gemini 3.6 flash": (["20261213-gemini-g1", "20261214-gx-ext-g1"],
                         ["20261213-gemini-g2", "20261214-gx-ext-g2"]),
}  # fmt: skip


def ancestors() -> dict[str, set[str]]:
    data = yaml.safe_load((REPO / "data/subjects/dsa/concepts.yaml").read_text(encoding="utf-8"))
    pre = {c["id"]: set(c.get("prerequisites") or []) for c in data["concepts"]}
    memo: dict[str, set[str]] = {}

    def up(c: str) -> set[str]:
        if c not in memo:
            memo[c] = set()
            for p in pre.get(c, ()):
                memo[c] |= {p, *up(p)}
        return memo[c]

    return {c: up(c) for c in pre}


def items_of(run_ids: list[str]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for rid in run_ids:
        rows = latest_items(read_jsonl(REPORTS / rid / "raw" / "items.jsonl"))
        out.update({k: dict(v) for k, v in rows.items() if not v.get("error")})
    return out


def cause(rec: dict[str, Any], anc: dict[str, set[str]]) -> str:
    gold = set(rec.get("gold_concepts") or [])
    matched = list(rec.get("matched") or [])
    if rec.get("is_on_topic") is False or not matched:
        return "off_topic_handling"
    short = rec.get("shortlist")
    if rec.get("classification_path") == "llm" and short and not gold & set(short):
        return "shortlist"
    top = matched[0]
    if top in set(rec.get("gold_prerequisites") or []) or any(
        top in anc.get(g, set()) for g in gold
    ):
        return "prerequisite_instead_of_asked"
    if top not in gold:
        return "classifier_choice_wrong"
    return "other"


def build() -> dict[str, Any]:
    anc = ancestors()
    res: dict[str, Any] = {}
    for prov, (g1_ids, g2_ids) in PAIRS.items():
        g1, g2 = items_of(g1_ids), items_of(g2_ids)
        rows = []
        for iid in sorted(set(g1) & set(g2)):
            a, b = metrics.concept_hit_at_k(g1[iid], 1), metrics.concept_hit_at_k(g2[iid], 1)
            if a == 1.0 and b == 0.0:
                rec = g2[iid]
                c = cause(rec, anc)
                rows.append({
                    "item_id": iid, "category": rec["category"], "cause": c,
                    "path": rec.get("classification_path"),
                    "question": rec["question"][:160], "gold": rec.get("gold_concepts"),
                    "g2_top3": (rec.get("matched") or [])[:3],
                    "gold_in_g2_top3": metrics.concept_hit_at_k(rec, 3) == 1.0,
                    "g1_top_context_concept": next((x["concept_id"] for x in g1[iid].get("contexts") or []), None),
                })  # fmt: skip
        counts = Counter(r["cause"] for r in rows)
        res[prov] = {
            "pairs_compared": len(set(g1) & set(g2)), "g2_worse": len(rows),
            "g2_better": sum(1 for i in set(g1) & set(g2)
                             if metrics.concept_hit_at_k(g1[i], 1) == 0.0
                             and metrics.concept_hit_at_k(g2[i], 1) == 1.0),
            "by_cause": {c: counts.get(c, 0) for c in CAUSES},
            "by_cause_and_path": dict(Counter(f"{r['cause']} ({r['path']})" for r in rows)),
            "items": rows, "runs": {"G-1": g1_ids, "G-2": g2_ids},
        }  # fmt: skip
    return res


def render(res: dict[str, Any]) -> str:
    L = ["# Retrieval error analysis: items where G-2 acc@1 is worse than G-1\n",
         "Generated by `evaluation/error_analysis.py` from the raw item records; no API calls. "
         "The cause rules and their order are in the script's docstring. Each item gets exactly one "
         "cause (the first rule that applies).\n"]  # fmt: skip
    for prov, d in res.items():
        L.append(f"\n## {prov}\n")
        L.append(f"Items compared (both G-1 and G-2 finished): {d['pairs_compared']}. G-2 worse on "
                 f"acc@1: **{d['g2_worse']}**; G-2 better: {d['g2_better']}. Runs: G-1 "
                 f"{', '.join(d['runs']['G-1'])}; G-2 {', '.join(d['runs']['G-2'])} (runs that do not exist yet are skipped).\n")  # fmt: skip
        L.append(md_table(["Cause", "Items"], [[c, str(n)] for c, n in d["by_cause"].items()]))
        L.append("\nBy cause and classification path: " + ", ".join(
            f"{k}: {v}" for k, v in sorted(d["by_cause_and_path"].items())) + ".\n")  # fmt: skip
        L.append(md_table(
            ["Item", "Category", "Cause", "Path", "Gold", "G-2 top 3", "Gold in G-2 top 3", "G-1 top chunk concept"],
            [[r["item_id"], r["category"], r["cause"], str(r["path"]), ", ".join(r["gold"] or []),
              ", ".join(r["g2_top3"]), "yes" if r["gold_in_g2_top3"] else "no",
              str(r["g1_top_context_concept"])] for r in d["items"]]))  # fmt: skip
        ex = d["items"][:3]
        if ex:
            L.append("\nExamples:\n")
            for r in ex:
                L.append(f"- **{r['item_id']}** ({r['category']}, {r['cause']}): \"{r['question']}\" "
                         f"Gold {r['gold']}; G-2 ranked {r['g2_top3']}; G-1's first chunk was from "
                         f"`{r['g1_top_context_concept']}`.")  # fmt: skip
    return "\n".join(L) + "\n"


def main() -> int:
    res = build()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    (OUT / "README.md").write_text(render(res), encoding="utf-8")
    print(
        json.dumps(
            {p: {"g2_worse": d["g2_worse"], **d["by_cause"]} for p, d in res.items()}, indent=1
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
