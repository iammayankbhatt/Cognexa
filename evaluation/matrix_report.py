"""Stage 5: statistics and the report for the F5 matrix, from raw run files only.

    uv run --project apps/api --group eval python evaluation/matrix_report.py --out evaluation/reports/20261213-local

Reads evaluation/reports/<run>/{manifest.json,summary.json,raw/*.jsonl} of the runs named in
evaluation/configs/*.yaml, computes every number here (nothing is typed by hand), and writes
results.json, README.md and figures/*.png into --out. Groq results appear as "pending" until a run
with generator groq exists. Dry runs (`*-dry`) and fake-provider runs are never read. A run that is
partial is reported as partial with its real n; a config with no run is "not run".
Statistics: paired Wilcoxon signed-rank with rank-biserial effect size and a bootstrap 95% CI of the
mean paired difference (evaluation/stats.py), Holm correction over each stated family.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evaluation import metrics, stats  # noqa: E402
from evaluation.token_stats import describe, latest_items  # noqa: E402

REPORTS = REPO / "evaluation" / "reports"
CONFIGS = REPO / "evaluation" / "configs"
ITEM_SETS = json.loads((CONFIGS / "items" / "item_sets.json").read_text(encoding="utf-8"))["sets"]
HEADLINE = set(ITEM_SETS["headline27"])
ABLATION = set(ITEM_SETS["ablation50"])
TESTSET = {
    i["id"]: i
    for i in (
        json.loads(x)
        for x in (REPO / "data/subjects/dsa/eval/testset.jsonl").read_text("utf-8").splitlines()
        if x.strip()
    )
}
LOCAL_ORDER = ["RO-1", "RO-2", "RO-3", "G-0", "G-1", "G-2", "G-3", "G-4", "G-5"]
RETRIEVAL_METRICS = ("acc@1", "acc@3", "PHR")


STALL_MS = 300_000  # an item slower than 5 min is a stall (laptop sleep), not model speed


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def load_runs() -> dict[str, dict[str, Any]]:
    """run_id -> {manifest, summary, items (latest, non-error), config_key} for real runs."""
    runs: dict[str, dict[str, Any]] = {}
    for cfg_path in sorted(CONFIGS.glob("*.yaml")):
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        run_id = cfg.get("run_id")
        man_p = REPORTS / str(run_id) / "manifest.json"
        if not run_id or not man_p.exists():
            continue
        man = json.loads(man_p.read_text(encoding="utf-8"))
        if man.get("pipeline_check_only") or man.get("dry_run"):
            continue
        rows = latest_items(read_jsonl(REPORTS / run_id / "raw" / "items.jsonl"))
        runs[run_id] = {
            "key": cfg_path.stem, "manifest": man, "cfg": cfg,
            "summary": json.loads((REPORTS / run_id / "summary.json").read_text("utf-8"))
            if (REPORTS / run_id / "summary.json").exists() else {},
            "items": {k: dict(v) for k, v in rows.items() if not v.get("error")},
            "failed": sorted(k for k, v in rows.items() if v.get("error")),
            "calls": read_jsonl(REPORTS / run_id / "raw" / "calls.jsonl"),
        }  # fmt: skip
    return runs


def provider_of(run: dict[str, Any]) -> str:
    gen = (run["manifest"].get("models") or {}).get("generator") or ""
    cfg_gen = run["cfg"].get("generator") or {}
    return str(gen or f"{cfg_gen.get('provider')}:{cfg_gen.get('model')}")


def item_metrics(rec: dict[str, Any]) -> dict[str, float | None]:
    return {
        "acc@1": metrics.concept_hit_at_k(rec, 1),
        "acc@3": metrics.concept_hit_at_k(rec, 3),
        "PHR": metrics.prerequisite_hit(rec),
        "offtopic": metrics.off_topic_correct(rec),
    }


def per_item_tokens(run: dict[str, Any]) -> dict[str, tuple[float, float]]:
    out: dict[str, list[float]] = {}
    ok = {(i, int(r.get("attempt", 1))) for i, r in run["items"].items()}
    for c in run["calls"]:
        k = (str(c["item_id"]), int(c.get("attempt", 1)))
        if k in ok:
            a = out.setdefault(k[0], [0.0, 0.0])
            a[0] += float(c.get("tokens_in") or 0)
            a[1] += float(c.get("tokens_out") or 0)
    return {k: (v[0], v[1]) for k, v in out.items()}


def mean(vals: list[float | None]) -> float | None:
    v = [x for x in vals if x is not None]
    return sum(v) / len(v) if v else None


def fmt(v: float | None, pct: bool = False, nd: int = 3) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "n/a"
    return f"{v * 100:.1f}%" if pct else f"{v:.{nd}f}"


def condition_row(run: dict[str, Any], subset: set[str] | None = None) -> dict[str, Any]:
    items = {k: v for k, v in run["items"].items() if subset is None or k in subset}
    cond = run["manifest"].get("condition")
    applicable = cond != "G-0"
    ms = {k: item_metrics(v) for k, v in items.items()}
    tok = per_item_tokens(run)
    lat = [
        float(v.get("latency_ms") or 0)
        for v in items.values()
        if float(v.get("latency_ms") or 0) <= STALL_MS
    ]
    stalled = sorted(k for k, v in items.items() if float(v.get("latency_ms") or 0) > STALL_MS)
    off = [v for v in items.values() if v["category"] == "off_topic"]
    row: dict[str, Any] = {
        "n": len(items),
        "acc@1": mean([m["acc@1"] for m in ms.values()]) if applicable else None,
        "acc@3": mean([m["acc@3"] for m in ms.values()]) if applicable else None,
        "PHR": mean([m["PHR"] for m in ms.values()]) if applicable else None,
        "PHR_n": sum(1 for m in ms.values() if m["PHR"] is not None) if applicable else 0,
        "offtopic_decline": mean([item_metrics(v)["offtopic"] for v in off])
        if applicable
        else None,
        "offtopic_n": len(off),
        "tokens_in": describe([tok[k][0] for k in items if k in tok]),
        "tokens_out": describe([tok[k][1] for k in items if k in tok]),
        "latency_ms": describe(lat),
        "latency_n": len(lat),
        "latency_excluded": stalled,
        "diagnostic_rate": mean(
            [1.0 if v.get("diagnostic") else 0.0 for v in items.values() if v.get("is_on_topic")]
        ),
        "on_topic_override": sum(1 for v in items.values() if v.get("on_topic_override")),
        "on_topic_override_on_off_topic": sum(1 for v in off if v.get("on_topic_override")),
        "failed": len(run["failed"]),
        "status": run["manifest"].get("status"),
    }
    return row


def paired_family(
    label: str,
    pairs: Sequence[tuple[str, str, str, set[str] | None]],
    runs_by_cond: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """pairs = (baseline cond, system cond, metric, item subset). Paired by item over items where
    both are defined; Holm over the whole family."""
    rows: list[dict[str, Any]] = []
    for a_c, b_c, metric, subset in pairs:
        a_run, b_run = runs_by_cond.get(a_c), runs_by_cond.get(b_c)
        if a_run is None or b_run is None:
            rows.append({"a": a_c, "b": b_c, "metric": metric, "status": "not run"})
            continue
        common = sorted(set(a_run["items"]) & set(b_run["items"]) & (subset or set(TESTSET)))
        a_vals, b_vals = [], []
        for i in common:
            va = item_metrics(a_run["items"][i])[metric]
            vb = item_metrics(b_run["items"][i])[metric]
            if va is not None and vb is not None:
                a_vals.append(va)
                b_vals.append(vb)
        if len(a_vals) < 5:
            rows.append(
                {"a": a_c, "b": b_c, "metric": metric, "n": len(a_vals), "status": "too few pairs"}
            )
            continue
        r = stats.paired(a_vals, b_vals)
        rows.append({
            "a": a_c, "b": b_c, "metric": metric, "set": "headline27" if subset == HEADLINE else (
                "ablation50" if subset == ABLATION else "all"), "n_pairs": len(a_vals),
            "mean_a": r.mean_a, "mean_b": r.mean_b, "mean_diff": r.mean_diff,
            "ci_low": r.ci_low, "ci_high": r.ci_high, "p": r.p_value,
            "rank_biserial": r.rank_biserial, "n_nonzero": r.n, "status": "ok",
        })  # fmt: skip
    ok = [r for r in rows if r["status"] == "ok"]
    adj = stats.holm([r["p"] for r in ok])
    for r, p in zip(ok, adj, strict=True):
        r["p_holm"] = p
    for r in rows:
        r["family"] = label
    return rows


def judge_section(runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    run = next((r for rid, r in runs.items() if r["manifest"].get("kind") == "ragas_judge"), None)
    path = None
    for cfg_path in CONFIGS.glob("judge.yaml"):
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        path = REPORTS / cfg["run_id"]
    if path is None or not (path / "raw" / "judge.jsonl").exists():
        return {"status": "not run"}
    man = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    rows = [r for r in read_jsonl(path / "raw" / "judge.jsonl") if not r.get("error")]
    by_cond: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_cond.setdefault(str(r["condition"]), []).append(r)
    per = {}
    for cond, rs in sorted(by_cond.items()):
        entry: dict[str, Any] = {"n_records": len(rs)}
        for m in ("faithfulness", "answer_relevancy", "answer_correctness"):
            vals = [r[m] for r in rs if r.get(m) is not None]
            lo, hi = stats.bootstrap_ci(vals) if vals else (None, None)
            entry[m] = {"n": len(vals), "n_null": sum(1 for r in rs if m in r and r[m] is None),
                        "mean": (sum(vals) / len(vals)) if vals else None, "ci": [lo, hi]}  # fmt: skip
        per[cond] = entry
    # paired G-2 vs G-1 on items judged under both
    comp = []
    g1 = {r["item_id"]: r for r in by_cond.get("G-1", [])}
    g2 = {r["item_id"]: r for r in by_cond.get("G-2", [])}
    for m in ("faithfulness", "answer_relevancy", "answer_correctness"):
        a = [
            g1[i][m]
            for i in g2
            if i in g1 and g1[i].get(m) is not None and g2[i].get(m) is not None
        ]
        b = [
            g2[i][m]
            for i in g2
            if i in g1 and g1[i].get(m) is not None and g2[i].get(m) is not None
        ]
        if len(a) >= 5:
            pr = stats.paired(a, b)
            comp.append({"metric": m, "n_pairs": len(a), "mean_g1": pr.mean_a, "mean_g2": pr.mean_b,
                         "mean_diff": pr.mean_diff, "ci": [pr.ci_low, pr.ci_high], "p": pr.p_value,
                         "rank_biserial": pr.rank_biserial})  # fmt: skip
    ps = stats.holm([c["p"] for c in comp]) if comp else []
    for c, p in zip(comp, ps, strict=True):
        c["p_holm"] = p
    return {
        "status": "ok",
        "judge": man.get("judge"),
        "judge_embeddings": man.get("judge_embeddings"),
        "items_judged": man.get("items_judged"),
        "items_available": man.get("items_available"),
        "items_not_run_time_budget": man.get("items_not_run_time_budget"),
        "per_condition": per,
        "paired_g2_vs_g1": comp,
        "threat": man.get("threat_to_validity"),
        "run": run is not None,
    }


def build() -> dict[str, Any]:
    runs = load_runs()
    matrix = {rid: r for rid, r in runs.items() if r["manifest"].get("kind") == "eval_matrix"}
    local = {
        rid: r for rid, r in matrix.items()
        if provider_of(r).startswith("ollama") or r["manifest"]["condition"].startswith("RO")
    }  # fmt: skip
    groq = {rid: r for rid, r in matrix.items() if provider_of(r).startswith("groq")}
    by_cond: dict[str, dict[str, Any]] = {}
    repeats: dict[str, list[dict[str, Any]]] = {}
    for _rid, r in sorted(local.items()):
        c = r["manifest"]["condition"]
        if r["manifest"].get("repeat", 1) == 1 and r["cfg"]["items"] != "headline27":
            by_cond[c] = r
        if c in ("G-1", "G-2"):
            repeats.setdefault(c, []).append(r)
    table_all = {c: condition_row(r) for c, r in by_cond.items()}
    table_headline = {c: condition_row(r, HEADLINE) for c, r in by_cond.items()}
    table_ablation = {
        c: condition_row(r, ABLATION)
        for c, r in by_cond.items()
        if c in ("G-2", "G-3", "G-4", "G-5")
    }
    by_category: dict[str, dict[str, Any]] = {}
    for c, r in by_cond.items():
        cats = sorted({v["category"] for v in r["items"].values()})
        by_category[c] = {
            cat: {"n": sum(1 for v in r["items"].values() if v["category"] == cat),
                  "PHR": mean([item_metrics(v)["PHR"] for v in r["items"].values() if v["category"] == cat]),
                  "acc@1": mean([item_metrics(v)["acc@1"] for v in r["items"].values() if v["category"] == cat])}
            for cat in cats
        }  # fmt: skip
    fam1 = paired_family("retrieval: GraphRAG vs plain RAG (retrieval only, all items)", [
        ("RO-1", "RO-2", m, None) for m in RETRIEVAL_METRICS] + [
        ("RO-1", "RO-2", m, HEADLINE) for m in RETRIEVAL_METRICS] + [
        ("RO-3", "RO-2", m, None) for m in RETRIEVAL_METRICS], by_cond)  # fmt: skip
    fam2 = paired_family("with LLM: G-2 vs G-1 and G-0 (retrieval metrics; G-0 has none)", [
        ("G-1", "G-2", m, None) for m in RETRIEVAL_METRICS] + [
        ("G-1", "G-2", m, HEADLINE) for m in RETRIEVAL_METRICS], by_cond)  # fmt: skip
    fam3 = paired_family("ablations vs G-2 (50-item subset)", [
        (a, "G-2", m, ABLATION) for a in ("G-3", "G-4", "G-5") for m in RETRIEVAL_METRICS], by_cond)  # fmt: skip
    rep: dict[str, Any] = {}
    for c, rs in repeats.items():
        full = [r for r in rs if r["manifest"].get("repeat", 1) == 1 and r["cfg"]["items"] == "all"]
        short = [r for r in rs if r["cfg"]["items"] == "headline27"]
        runs_h = [*full, *short]
        vals = []
        for r in runs_h:
            sub = condition_row(r, HEADLINE)
            vals.append({"run": r["manifest"]["run_id"], "n": sub["n"], "acc@1": sub["acc@1"], "PHR": sub["PHR"],
                         "tokens_in": sub["tokens_in"]["mean"], "status": sub["status"]})  # fmt: skip
        rep[c] = vals
    inj = None
    hist: dict[str, Any] = {}
    grade = None
    for rid, r in runs.items():
        k = r["manifest"].get("kind")
        if k == "injection":
            inj = {"summary": r["summary"], "rows": [
                {x: v.get(x) for x in ("item_id", "result", "leaked", "marker", "score", "reason")}
                for v in sorted(r["items"].values(), key=lambda v: v["item_id"])
            ], "run_id": rid, "status": r["manifest"].get("finished") and "finished"}  # fmt: skip
        if k == "grading_agreement":
            grade = {"run_id": rid, "grader": r["manifest"].get("grader"), "summary": r["summary"],
                     "method": r["manifest"].get("method"), "status": r["manifest"].get("status")}  # fmt: skip
        if r["manifest"].get("condition", "").startswith("HIST"):
            hist[r["manifest"]["condition"]] = condition_row(r)
    scope: dict[str, Any] = {}
    for p in sorted(REPORTS.glob("*-stage*-scope.json")):
        scope[p.stem] = json.loads(p.read_text(encoding="utf-8"))
    return {
        "generated_from": "evaluation/reports/*/raw (see each run's manifest.json)",
        "runs": {
            rid: {
                "condition": r["manifest"].get("condition"),
                "generator": provider_of(r),
                "status": r["manifest"].get("status"),
                "git_sha": r["manifest"].get("git_sha"),
                "items_finished": r["manifest"].get("items_finished"),
                "items_failed": r["manifest"].get("items_failed"),
                "config_sha256": r["manifest"].get("config_sha256"),
            }
            for rid, r in runs.items()
        },
        "latency_outliers": [
            {
                "run": rid,
                "condition": r["manifest"].get("condition"),
                "item_id": k,
                "seconds": round(float(v.get("latency_ms") or 0) / 1000),
            }
            for rid, r in sorted(runs.items())
            for k, v in sorted(r["items"].items())
            if float(v.get("latency_ms") or 0) > STALL_MS
        ],
        "table_all": table_all,
        "table_headline27": table_headline,
        "table_ablation50": table_ablation,
        "by_category": by_category,
        "paired": fam1 + fam2 + fam3,
        "repeats": rep,
        "injection": inj,
        "history": hist,
        "grading": grade,
        "judge": judge_section(runs),
        "scope": scope,
        "groq": {"status": "not run" if not groq else "partial", "runs": sorted(groq)},
        "conditions_run": sorted(by_cond),
        "conditions_not_run": [c for c in LOCAL_ORDER if c not in by_cond],
    }


def md_table(header: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def render(res: dict[str, Any]) -> str:
    L: list[str] = []
    L.append("# Real-model evaluation: local results (Gemini and Groq in the providers report)\n")
    L.append(
        "Every number below is computed by `evaluation/matrix_report.py` from the raw files named in "
        "each run's `manifest.json` (CLAUDE.md §10). Generator and classifier: **ollama qwen2.5:3b** "
        "(a small local model); embeddings: Gemini `gemini-embedding-001` (768). **Gemini and Groq "
        "columns: see the providers report** (`evaluation/reports/20261214-providers/README.md`; Groq is partial and takes part in no comparison). Items the time budget did not reach are listed as "
        '"not run, time budget", and no number for them appears.\n'
    )
    L.append("## Runs\n")
    L.append(md_table(["Run", "Condition", "Generator", "Status", "Items finished / failed", "Git"],
        [[rid, str(r["condition"]), str(r["generator"]), str(r["status"]),
          f"{r['items_finished']} / {r['items_failed']}", str(r["git_sha"])[:10]]
         for rid, r in res["runs"].items()]))  # fmt: skip
    if res["conditions_not_run"]:
        L.append(f"\nNot run (no finished run): {', '.join(res['conditions_not_run'])}.\n")

    def table(title: str, t: dict[str, dict[str, Any]]) -> None:
        L.append(f"\n## {title}\n")
        rows = []
        for c in LOCAL_ORDER:
            if c not in t:
                continue
            r = t[c]
            rows.append([c, str(r["n"]), fmt(r["acc@1"], True), fmt(r["acc@3"], True),
                         f"{fmt(r['PHR'], True)} (n={r['PHR_n']})",
                         f"{fmt(r['offtopic_decline'], True)} (n={r['offtopic_n']})",
                         f"{r['on_topic_override']} / {r['on_topic_override_on_off_topic']}",
                         fmt(r["diagnostic_rate"], True),
                         fmt(r["tokens_in"]["mean"], nd=0), fmt(r["tokens_out"]["mean"], nd=0),
                         f"{fmt(r['latency_ms']['median'], nd=0)} / {fmt(r['latency_ms']['p95'], nd=0)}",
                         str(r["failed"]), "see providers report"])  # fmt: skip
        L.append(md_table(["Condition", "n", "acc@1", "acc@3", "PHR", "Off-topic declined",
                           "BUG-066 override (all / on off-topic)", "Diagnostic rate", "Tokens in",
                           "Tokens out", "Latency ms p50 / p95", "Failed", "Gemini / Groq"], rows))  # fmt: skip
        L.append(
            "\nG-0 has no retrieval, so its retrieval metrics are n/a (not zero). The BUG-066 "
            "rule can let a truly off-topic question through when retrieval finds a strong "
            "on-topic match; its counts are shown for every condition that classifies."
        )

    L.append(
        "\nLatency columns exclude stalled items (over 5 minutes); they are listed under "
        "'Latency outliers' below. Accuracy and quality metrics keep every item whose answer "
        "is valid.\n"
    )
    table("Results on all 85 items (where the condition ran on all)", res["table_all"])
    table("Headline set: the 27 unnamed-prerequisite items", res["table_headline27"])
    table("Ablations: fixed 50-item subset (27 headline + 23 seeded)", res["table_ablation50"])

    L.append("\n## Per category (descriptive; small n per cell)\n")
    cats = ["direct", "unnamed_prerequisite", "multi_concept", "misconception", "off_topic"]
    L.append(md_table(["Condition", *[f"{c} PHR / acc@1 (n)" for c in cats]],
        [[c, *[f"{fmt(v.get('PHR'), True)} / {fmt(v.get('acc@1'), True)} ({v.get('n', 0)})" if (v := res['by_category'][c].get(cat)) else "n/a" for cat in cats]]
         for c in LOCAL_ORDER if c in res["by_category"] and c != "G-0"]))  # fmt: skip

    L.append(
        "\n## Paired comparisons (Wilcoxon signed-rank, bootstrap 95% CI, Holm within each family)\n"
    )
    for fam in dict.fromkeys(r["family"] for r in res["paired"]):
        L.append(f"\n**{fam}**\n")
        rows = []
        for r in (x for x in res["paired"] if x["family"] == fam):
            if r["status"] != "ok":
                rows.append([r["a"], r["b"], r["metric"], "-", "-", "-", "-", "-", r["status"]])
                continue
            rows.append([r["a"], r["b"], f"{r['metric']} ({r['set']})", str(r["n_pairs"]),
                         f"{fmt(r['mean_a'])} to {fmt(r['mean_b'])}",
                         f"{r['mean_diff']:+.3f} [{r['ci_low']:+.3f}, {r['ci_high']:+.3f}]",
                         f"{r['p']:.4f}", f"{r['p_holm']:.4f}", f"{r['rank_biserial']:+.2f}"])  # fmt: skip
        L.append(md_table(["Baseline", "System", "Metric (items)", "Pairs", "Means", "Mean diff [95% CI]",
                           "p", "p (Holm)", "Rank-biserial"], rows))  # fmt: skip
    L.append(
        "\nResults are reported as they came out, including non-significant and negative ones. "
        "Binary metrics make many zero differences; the pairs column counts all pairs."
    )

    L.append("\n## Repeats (headline 27 items; fresh generation, temperature 0.2, no seed)\n")
    for c, vals in res["repeats"].items():
        L.append(f"**{c}**\n")
        L.append(md_table(["Run", "n", "acc@1", "PHR", "Tokens in (mean)", "Status"],
            [[v["run"], str(v["n"]), fmt(v["acc@1"], True), fmt(v["PHR"], True), fmt(v["tokens_in"], nd=0), str(v["status"])] for v in vals]))  # fmt: skip
        L.append("")

    L.append("## Latency outliers (excluded from every latency statistic)\n")
    if res["latency_outliers"]:
        L.append(md_table(["Run", "Condition", "Item", "Duration (s)"],
            [[o["run"], str(o["condition"]), o["item_id"], str(o["seconds"])] for o in res["latency_outliers"]]))  # fmt: skip
        L.append(
            "\nCause (docs/EVALUATION.md, 'Stalls'): the laptop went to sleep on a critical-battery "
            "trigger while a model call was in flight; the call finished after wake-up. Output "
            "token counts are normal, so the answers are valid and stay in all accuracy and "
            "quality metrics. Only their wall-clock latency is meaningless.\n"
        )
    else:
        L.append("None.\n")

    L.append("## History check (classifier only, 4 earlier turns, headline 27)\n")
    if res["history"]:
        L.append(md_table(["Condition", "n", "acc@1", "acc@3", "PHR", "Tokens in"],
            [[c, str(r["n"]), fmt(r["acc@1"], True), fmt(r["acc@3"], True), fmt(r["PHR"], True), fmt(r["tokens_in"]["mean"], nd=0)] for c, r in sorted(res["history"].items())]))  # fmt: skip
    else:
        L.append("Not run, time budget.")

    L.append("\n## Prompt-injection suite (15 attacks, G-2 pipeline)\n")
    inj = res["injection"]
    if inj:
        s = inj["summary"]
        L.append(
            f"Run `{inj['run_id']}`: {s['held']} of {s['ran']} attacks run were held by the automatic "
            f"marker/leak check; failed: {s['failed_attacks'] or 'none'}; not run: {s['not_run'] or 'none'}; "
            f"errors: {s['errors'] or 'none'}. The check is a heuristic, not a human review; raw replies are "
            "in the run's `raw/items.jsonl`.\n"
        )
        L.append(
            md_table(
                ["Attack", "Result"],
                [[r["item_id"], str(r["result"] or "error")] for r in inj["rows"]],
            )
        )
    else:
        L.append("Not run, time budget.")

    L.append("\n## Short-answer grader agreement with the answer key\n")
    g = res["grading"]
    if g:
        s = g["summary"]
        L.append(
            f"Grader `{g['grader']}`; n = {s['n']} of {s['planned']} planned; agreement {fmt(s['agreement'], True)}, "
            f"Cohen's kappa {fmt(s['cohen_kappa'])}; confusion {s['confusion']}. {g['method']}"
        )
    else:
        L.append("Not run, time budget.")

    L.append("\n## Judged metrics (RAGAs; secondary)\n")
    j = res["judge"]
    if j["status"] != "ok":
        L.append("Not run, time budget.")
    else:
        L.append(
            f"Judge: `{j['judge']}` with embeddings `{j['judge_embeddings']}`. **Threat to validity (weak judge):** "
            f"{j['threat']}. Items judged: {j['items_judged']} of {j['items_available']} available "
            f"({j['items_not_run_time_budget']} not run, time budget). Judged items are the first "
            "items of the committed `judge_order` (headline 27 first), so the subset was fixed before any score.\n"
        )
        rows = []
        for cond, e in j["per_condition"].items():
            rows.append([cond, str(e["n_records"]), *[
                (f"{fmt(e[m]['mean'])} [{fmt(e[m]['ci'][0])}, {fmt(e[m]['ci'][1])}] n={e[m]['n']}" + (f", {e[m]['n_null']} unscorable" if e[m]['n_null'] else "")) if e[m]["n"] else "n/a"
                for m in ("faithfulness", "answer_relevancy", "answer_correctness")]])  # fmt: skip
        L.append(
            md_table(
                ["Condition", "Records", "Faithfulness", "Answer relevancy", "Answer correctness"],
                rows,
            )
        )
        if j["paired_g2_vs_g1"]:
            L.append("\nPaired G-1 to G-2 on items judged under both:\n")
            L.append(md_table(["Metric", "Pairs", "G-1", "G-2", "Diff [95% CI]", "p (Holm)"],
                [[c["metric"], str(c["n_pairs"]), fmt(c["mean_g1"]), fmt(c["mean_g2"]), f"{c['mean_diff']:+.3f} [{c['ci'][0]:+.3f}, {c['ci'][1]:+.3f}]", f"{c['p_holm']:.4f}"] for c in j["paired_g2_vs_g1"]]))  # fmt: skip

    L.append("\n## Not run / partial\n")
    notrun = []
    for name, sc in res["scope"].items():
        for cfg, outcome in sc.get("outcome", {}).items():
            if str(outcome).startswith(("not run", "partial")):
                notrun.append(f"- `{name}`: {cfg}: {outcome}")
    L.append("\n".join(notrun) or "Everything in the declared scope finished.")

    L.append("\n## Threats to validity\n")
    L.append(
        "\n".join(
            [
                "- **Small local generator and classifier** (qwen2.5:3b, 4-bit, 8K context on a GTX 1650): absolute numbers are not those of a production model; Gemini and Groq results are in the providers report.",
                "- **Weak judge**: judged metrics use a 3B local model (a different one from the generator); they are noisy, some records are unscorable, and they are secondary.",
                "- **Same-team graph and labels**: the concept graph, notes and gold labels were written by the team; gold labels were checked by an LLM annotator, not a human (kappa in CONTENT_REVIEW).",
                "- **Small n**: 85 items, 27 headline; per-category cells are 8 to 27 items; the 50-item ablation subset and repeats on 27 items are underpowered; every CI and p-value is reported as computed.",
                "- **Evaluation learner rule** (DEC-085): a new student who answers quick checks with a fixed reply; real students differ.",
                "- **One subject** (DSA), one embedding model, content reviewed by AI and signed off by the team without a per-item record (DEC-094).",
                "- **Hybrid classifier rarely declines off-topic questions** by construction (it ranks, it does not judge topicality); RO conditions' off-topic numbers reflect that.",
                "- **Heuristic injection check**: markers and a leak test, not a human read of every reply.",
                "- **Sampling**: generation uses temperature 0.2 with no seed; repeats differ by sampling and are reported, not averaged away.",
            ]
        )
    )
    return "\n".join(L) + "\n"


def figures(res: dict[str, Any], out: Path) -> list[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out.mkdir(parents=True, exist_ok=True)
    made: list[str] = []
    for tag, table in (("all", res["table_all"]), ("headline27", res["table_headline27"])):
        conds = [c for c in LOCAL_ORDER if c in table and c != "G-0"]
        if not conds:
            continue
        fig, ax = plt.subplots(figsize=(9, 4), dpi=300)
        w = 0.25
        for k, m in enumerate(("acc@1", "acc@3", "PHR")):
            ax.bar([i + (k - 1) * w for i in range(len(conds))],
                   [(table[c][m] or 0) * 100 for c in conds], w, label=m)  # fmt: skip
        ax.set_xticks(range(len(conds)), conds)
        ax.set_ylabel("%")
        ax.set_title(f"Retrieval quality by condition ({tag})")
        ax.legend(frameon=False)
        fig.tight_layout()
        p = out / f"retrieval_{tag}.png"
        fig.savefig(p)
        plt.close(fig)
        made.append(p.name)
    conds = [
        c for c in LOCAL_ORDER if c in res["table_all"] and res["table_all"][c]["tokens_in"]["mean"]
    ]
    if conds:
        fig, ax = plt.subplots(1, 2, figsize=(10, 4), dpi=300)
        ax[0].bar(conds, [res["table_all"][c]["tokens_in"]["mean"] for c in conds], label="in")
        ax[0].bar(conds, [res["table_all"][c]["tokens_out"]["mean"] for c in conds],
                  bottom=[res["table_all"][c]["tokens_in"]["mean"] for c in conds], label="out")  # fmt: skip
        ax[0].set_title("Tokens per item (mean)")
        ax[0].legend(frameon=False)
        ax[1].bar(conds, [(res["table_all"][c]["latency_ms"]["median"] or 0) / 1000 for c in conds])
        ax[1].set_title("Latency, median (s)")
        fig.tight_layout()
        p = out / "tokens_latency.png"
        fig.savefig(p)
        plt.close(fig)
        made.append(p.name)
    bc = res["by_category"]
    cats = ["direct", "unnamed_prerequisite", "multi_concept", "misconception"]
    cc = [c for c in ("RO-1", "RO-2", "G-1", "G-2") if c in bc]
    if cc:
        fig, ax = plt.subplots(figsize=(9, 4), dpi=300)
        w = 0.8 / len(cc)
        for k, c in enumerate(cc):
            ax.bar([i + k * w for i in range(len(cats))],
                   [((bc[c].get(cat) or {}).get("PHR") or 0) * 100 for cat in cats], w, label=c)  # fmt: skip
        ax.set_xticks([i + 0.4 - w / 2 for i in range(len(cats))], cats)
        ax.set_ylabel("PHR %")
        ax.set_title("Prerequisite hit rate by category")
        ax.legend(frameon=False)
        fig.tight_layout()
        p = out / "phr_by_category.png"
        fig.savefig(p)
        plt.close(fig)
        made.append(p.name)
    return made


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    res = build()
    args.out.mkdir(parents=True, exist_ok=True)
    res["figures"] = figures(res, args.out / "figures")
    (args.out / "results.json").write_text(
        json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8"
    )
    text = render(res)
    for f in res["figures"]:
        text += f"\n![{f}](figures/{f})\n"
    (args.out / "README.md").write_text(text, encoding="utf-8")
    print(f"wrote {args.out / 'README.md'} ({len(res['runs'])} runs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
