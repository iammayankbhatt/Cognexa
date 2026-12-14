"""Cross-provider report: local (qwen2.5:3b), Gemini (gemini-3.6-flash) and Groq (partial), from raw files.

    uv run --project apps/api --group eval python evaluation/provider_report.py

Writes evaluation/reports/20261214-providers/{results.json,README.md}, docs/research/PART2_RESULTS_PACK.md
and the generated block of evaluation/reports/LATEST.md. Every number comes from the raw files named in
each run's manifest.json (CLAUDE.md section 10); nothing is typed by hand. Providers are separate
columns. The Groq column holds only what was run and is labelled partial, not part of any comparison.
Statistics (evaluation/stats.py): paired Wilcoxon signed-rank, rank-biserial r, bootstrap 95% CI of the
mean paired difference, Holm correction over the family named in each table. No user-study section.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evaluation import matrix_report as mr  # noqa: E402
from evaluation import provider_extra, research_figures, stats  # noqa: E402
from evaluation.token_stats import latest_items  # noqa: E402

REPORTS = mr.REPORTS
OUT = REPORTS / "20261214-providers"
PACK = REPO / "docs" / "research" / "PART2_RESULTS_PACK.md"
LATEST = REPORTS / "LATEST.md"
G55 = set(mr.ITEM_SETS["groq55"])
SUBSETS = {"headline27": mr.HEADLINE, "all55": G55, "all85": set(mr.TESTSET)}
# Holm families: the first report's family (headline27 + all55, as reported before the extension)
# is kept unchanged; the 85-item analysis is its own family.
FAMILIES = (("headline27", "all55"), ("all85",))
CONDS = ("G-0", "G-1", "G-2")
ANSWER_LIMIT = 900
METRICS = ("acc@1", "acc@3", "PHR")
BEGIN, END = "<!-- providers:begin -->", "<!-- providers:end -->"


def pick(runs: dict[str, Any], prefix: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in runs.values():
        if r["manifest"].get("kind") != "eval_matrix" or not mr.provider_of(r).startswith(prefix):
            continue
        if r["manifest"].get("repeat", 1) != 1 or r["cfg"]["items"] == "headline27":
            continue
        if prefix == "ollama" and not r["key"].endswith("-r1"):
            continue
        if r["cfg"].get("supplementary") or r["key"].startswith(("gx-ext-", "gx-g")):
            continue  # extensions merge below; supplementary and ablation runs are reported apart
        out[r["manifest"]["condition"]] = r
    if prefix == "gemini":  # the 30-item extension completes the 55-item runs to all 85 items
        for r in runs.values():
            c = r["manifest"].get("condition")
            if r["key"].startswith("gx-ext-") and c in out:
                out[c] = merge(out[c], r)
    return {c: out[c] for c in CONDS if c in out}


def merge(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """One condition whose items are split over two runs (disjoint item sets)."""
    ma, mb = a["manifest"], b["manifest"]
    ca, cb = (
        (ma.get("cost") or {}).get("this_run") or {},
        (mb.get("cost") or {}).get("this_run") or {},
    )
    both = ma.get("status") == mb.get("status") == "complete"
    man = {
        **ma, "run_id": f"{ma['run_id']} + {mb['run_id']}",
        "status": "complete" if both else f"{ma.get('status')} + {mb.get('status')}",
        "cost": {"this_run": {k: round(float(ca.get(k, 0)) + float(cb.get(k, 0)), 4)
                              for k in ("usd", "inr", "tokens_in", "tokens_out")}},
    }  # fmt: skip
    return {**a, "manifest": man, "items": {**a["items"], **b["items"]},
            "failed": [*a["failed"], *b["failed"]], "calls": [*a["calls"], *b["calls"]]}  # fmt: skip


def truncated(run: dict[str, Any], items: set[str]) -> int:
    """Final-attempt answer calls that used (almost) the whole answer output limit of the run
    (900 in every main run; the supplementary runs record their own limit in the manifest)."""
    limit = int((run["manifest"].get("max_tokens") or {}).get("answer") or ANSWER_LIMIT)
    ok = {(i, int(r.get("attempt", 1))) for i, r in run["items"].items() if i in items}
    return sum(
        1 for c in run["calls"]
        if c.get("role") == "answer" and not c.get("replayed")
        and (str(c["item_id"]), int(c.get("attempt", 1))) in ok
        and int(c.get("tokens_out") or 0) >= limit - 8
    )  # fmt: skip


def cell(run: dict[str, Any], subset: set[str]) -> dict[str, Any]:
    row = mr.condition_row(run, subset)
    real = [c for c in run["calls"] if not c.get("replayed")]
    row["trunc_answers"] = truncated(run, subset)
    row["real_calls"], row["replayed_calls"] = len(real), len(run["calls"]) - len(real)
    row["real_tokens_in"] = sum(int(c.get("tokens_in") or 0) for c in real)
    row["real_tokens_out"] = sum(int(c.get("tokens_out") or 0) for c in real)
    row["thinking_tokens"] = sum(int(c.get("reasoning_tokens") or 0) for c in real)
    return row


def latency_pairs(a: dict[str, Any], b: dict[str, Any], subset: set[str]) -> dict[str, Any]:
    ids = sorted(set(a["items"]) & set(b["items"]) & subset)
    xs, ys = [], []
    for i in ids:
        la, lb = (
            float(a["items"][i].get("latency_ms") or 0),
            float(b["items"][i].get("latency_ms") or 0),
        )
        if la <= mr.STALL_MS and lb <= mr.STALL_MS:
            xs.append(la / 1000)
            ys.append(lb / 1000)
    r = stats.paired(xs, ys)
    return {"metric": "latency_s", "n_pairs": len(xs), "mean_a": r.mean_a, "mean_b": r.mean_b,
            "mean_diff": r.mean_diff, "ci_low": r.ci_low, "ci_high": r.ci_high, "p": r.p_value,
            "rank_biserial": r.rank_biserial, "status": "ok"}  # fmt: skip


def paired_block(runs_by_cond: dict[str, Any]) -> list[dict[str, Any]]:
    """G-2 vs G-1 (b minus a). Holm per provider and per family in FAMILIES (3 retrieval metrics
    x the family's item sets); latency has its own Holm family per FAMILIES entry."""
    out: list[dict[str, Any]] = []
    for fam in FAMILIES:
        rows: list[dict[str, Any]] = []
        for name in fam:
            subset = SUBSETS[name]
            for r in mr.paired_family(
                "x", [("G-1", "G-2", m, subset) for m in METRICS], runs_by_cond
            ):
                r["subset"] = name
                rows.append(r)
        ok = [r for r in rows if r["status"] == "ok"]
        for r, p in zip(ok, stats.holm([r["p"] for r in ok]), strict=True):
            r["p_holm"] = p
        lat = []
        for name in fam:
            x = latency_pairs(runs_by_cond["G-1"], runs_by_cond["G-2"], SUBSETS[name])
            x["subset"] = name
            lat.append(x)
        for r, p in zip(lat, stats.holm([r["p"] for r in lat]), strict=True):
            r["p_holm"] = p
        out += rows + lat
    return out


def tp_run(run_id: str) -> dict[str, Any] | None:
    man_p = REPORTS / run_id / "manifest.json"
    if not man_p.exists():
        return None
    man = json.loads(man_p.read_text(encoding="utf-8"))
    rows = latest_items(mr.read_jsonl(REPORTS / run_id / "raw" / "items.jsonl"))
    return {
        "manifest": {**man, "condition": "F2"}, "cfg": {}, "run_id": run_id,
        "items": {k: dict(v) for k, v in rows.items() if not v.get("error")},
        "failed": sorted(k for k, v in rows.items() if v.get("error")),
        "calls": mr.read_jsonl(REPORTS / run_id / "raw" / "calls.jsonl"),
    }  # fmt: skip


def f2_section() -> dict[str, Any]:
    spec = {
        "qwen2.5:3b baseline (flags off)": "20261211-tp-baseline-qwen25",
        "qwen2.5:3b final (shortlist, skip, trim)": "20261212-tp-final2-qwen25",
        "Groq F2 final (shortlist, skip, trim)": "20261214-tp-groq-f2-final",
        "Groq F2 baseline (flags off)": "20261214-tp-groq-f2-baseline",
    }
    out: dict[str, Any] = {}
    for label, rid in spec.items():
        run = tp_run(rid)
        if run is None:
            out[label] = {"run_id": rid, "status": "not run (optional confirmation, not started)"}
            continue
        sample = set(run["items"])
        row = cell(run, sample)
        out[label] = {"run_id": rid, "status": run["manifest"].get("status"), **{
            k: row[k] for k in ("n", "acc@1", "PHR", "PHR_n", "tokens_in", "tokens_out",
                                "latency_ms", "diagnostic_rate", "failed", "real_tokens_in",
                                "real_tokens_out", "thinking_tokens")}}  # fmt: skip
    return out


def read_note_lines() -> dict[str, Any]:
    summ = json.loads((REPORTS / "20261212-gold-label-check" / "summary.json").read_text("utf-8"))
    review = (REPO / "docs" / "CONTENT_REVIEW.md").read_text(encoding="utf-8").splitlines()
    keep = [ln for ln in review if ln.startswith(("Counts from", '"Fixed" counts files'))]
    return {"gold_label_check": {"overall": summ["overall"], "subset": summ["subset"]},
            "content_review_lines": keep}  # fmt: skip


def build() -> dict[str, Any]:
    runs = mr.load_runs()
    local, gem, groq = pick(runs, "ollama"), pick(runs, "gemini"), pick(runs, "groq")
    cols: dict[str, Any] = {}
    for prov, rr in (("local", local), ("gemini", gem), ("groq", groq)):
        cols[prov] = {
            c: {
                "run_id": r["manifest"]["run_id"],
                "status": r["manifest"].get("status"),
                "generator": mr.provider_of(r),
                "git_sha": r["manifest"].get("git_sha"),
                "thinking_level": r["manifest"].get("thinking_level"),
                "cost": (r["manifest"].get("cost") or {}).get("this_run"),
                **{name: cell(r, sub) for name, sub in SUBSETS.items()},
            }
            for c, r in rr.items()
        }
    paired = {
        p: paired_block(rr)
        for p, rr in (("local", local), ("gemini", gem))
        if "G-2" in rr and "G-1" in rr
    }
    agree: list[dict[str, Any]] = []
    for sub in SUBSETS:
        for m in (*METRICS, "latency_s"):
            sg, ci, ph = {}, {}, {}
            for p, rows in paired.items():
                r = next(x for x in rows if x.get("subset") == sub and x["metric"] == m)
                sg[p], ci[p], ph[p] = r["mean_diff"], [r["ci_low"], r["ci_high"]], r["p_holm"]
            sign = {p: (1 if v > 1e-12 else -1 if v < -1e-12 else 0) for p, v in sg.items()}
            if 0 in sign.values():
                same = len(set(sign.values())) == 1
                label = "no difference on either" if same else "one side shows no difference"
            else:
                label = "yes" if len(set(sign.values())) == 1 else "no (opposite)"
            agree.append({"subset": sub, "metric": m, "mean_diff": sg, "ci": ci, "p_holm": ph,
                          "label": label})  # fmt: skip
    local_abl = {
        r["manifest"]["condition"]: r
        for r in runs.values()
        if r["key"] in ("g2-r1", "g3", "g4", "g5")
    }
    extra = provider_extra.build(gem, local_abl, cell) if gem else {}
    return {
        "generated_from": "evaluation/reports/*/raw (see each run's manifest.json)",
        **extra,
        "columns": cols, "paired_g2_minus_g1": paired, "direction": agree,
        "f2": f2_section(), "f3": read_note_lines(),
        "gemini_cost": {c: v["cost"] for c, v in cols["gemini"].items()},
        "plan_files": ["evaluation/reports/20261214-groq-plan.json", "evaluation/reports/20261214-gemini-plan.json"],
    }  # fmt: skip


def pc(v: Any) -> str:
    return mr.fmt(v, True)


def n0(v: Any) -> str:
    return mr.fmt(v, nd=0)


def render(res: dict[str, Any]) -> str:
    L: list[str] = []
    cols = res["columns"]
    L.append("# Part 2 results pack: local, Gemini and Groq (separate columns)\n")
    L.append(
        "Generated by `evaluation/provider_report.py` from the raw run files; every number comes "
        "from a script and a raw log (CLAUDE.md section 10). No user-study section. Providers are "
        "never mixed: **local** = ollama qwen2.5:3b (classifier, controller, generator), **Gemini** = "
        "gemini-3.6-flash at thinking level `minimal`, **Groq** = openai/gpt-oss-120b, partial, "
        "**not part of any comparison**. All use the same 85-item test set, the same embeddings "
        "(gemini-embedding-001), the same frozen pipeline (git tag `eval-freeze`) and the same item "
        "sets: the 27 headline items (unnamed prerequisite) and the 55-item seeded sample "
        "(seed 2026; the 27 headline items plus 28 others chosen before any run, "
        "`evaluation/reports/20261214-groq-plan.json`). The 55 are a seeded subset of 85, n = 55.\n"
    )
    for sub, title in (
        ("headline27", "27 headline items"),
        ("all55", "55-item seeded subset"),
        ("all85", "full 85-item test set (Gemini: the 55-item runs plus the 30-item extension)"),
    ):
        L.append(f"\n## Results on the {title}\n")
        rows = []
        for prov, label in (
            ("local", "local qwen2.5:3b"),
            ("gemini", "Gemini 3.6 flash"),
            ("groq", "Groq gpt-oss-120b (partial, not compared)"),
        ):
            for c in CONDS:
                d = cols[prov].get(c)
                if d is None:
                    rows.append([label, c, "not run", *["" for _ in range(9)]])
                    continue
                r = d[sub]
                status = d["status"] if prov != "groq" else f"{d['status']}"
                rows.append([label, c, f"{r['n']} ({status})", pc(r["acc@1"]), pc(r["acc@3"]),
                             f"{pc(r['PHR'])} (n={r['PHR_n']})", n0(r["tokens_in"]["mean"]),
                             n0(r["tokens_out"]["mean"]),
                             f"{n0(r['latency_ms']['median'])} / {n0(r['latency_ms']['p95'])}",
                             str(r["trunc_answers"]), str(r["failed"])])  # fmt: skip
        L.append(
            mr.md_table(
                [
                    "Provider",
                    "Cond.",
                    "n (run status)",
                    "acc@1",
                    "acc@3",
                    "PHR",
                    "Tokens in",
                    "Tokens out (incl. thinking)",
                    "Latency ms p50 / p95",
                    "Answers at the 900-token limit",
                    "Failed",
                ],
                rows,
            )
        )
    L.append(
        "\nG-0 has no retrieval, so its retrieval metrics are blank (not zero). Latency excludes "
        "stalled items (over 5 minutes; local laptop sleeps). Groq rows are what was actually run "
        "on day 1 (G-2 and G-0 items in the seeded order, not a selection) and are not "
        'comparable to anything. "Failed" on a Groq row counts attempts Groq refused at its '
        "daily token limit (HTTP 429), not model failures. Metrics are undefined for items without "
        "a gold concept (off-topic) or without gold prerequisites, so the number of pairs below can "
        "be smaller than the item set.\n"
    )
    L.append("\n## Gemini: tokens and cost per configuration\n")
    rows = []
    for c in CONDS:
        d = cols["gemini"].get(c)
        if not d:
            continue
        a = d["all55"]
        cost = d["cost"] or {}
        rows.append([c, d["run_id"], d["generator"], str(d["thinking_level"]), d["status"],
                     str(a["real_calls"]), str(a["replayed_calls"]), f"{a['real_tokens_in']:,}",
                     f"{a['real_tokens_out']:,}", f"{a['thinking_tokens']:,}",
                     f"${cost.get('usd', 0):.3f}", f"Rs {cost.get('inr', 0):.2f}"])  # fmt: skip
    L.append(
        mr.md_table(
            [
                "Cond.",
                "Run",
                "Model",
                "Thinking",
                "Status",
                "Real calls",
                "Replayed",
                "Tokens in",
                "Tokens out",
                "Thinking tokens",
                "Cost USD",
                "Cost INR",
            ],
            rows,
        )
    )
    plan = json.loads((REPORTS / "20261214-gemini-plan.json").read_text("utf-8"))
    pr = plan["pricing"]
    L.append(
        f"\nPrice used: ${pr['usd_per_1m_input']} input / ${pr['usd_per_1m_output']} output per 1M tokens "
        f"(Standard, paid tier, promotional until 2026-12-31; {pr['source']}, read {pr['read_on']}); "
        f"Rs {pr['inr_per_usd']} per dollar. Cost is the estimate from provider-reported tokens "
        "(cached input priced as input; embedding calls not counted), not an invoice. The first 3 "
        "items of G-2 were reused from the dry run with the same settings (replayed calls). The "
        "default-thinking dry run, which truncated every answer, is excluded and recorded as "
        "decision_1 in the plan file.\n"
    )
    L.append("\n## Paired statistics: G-2 (GraphRAG) minus G-1 (plain RAG)\n")
    L.append(
        "Paired by item (Wilcoxon signed-rank; rank-biserial r; bootstrap 95% CI of the mean "
        "difference, 2000 resamples). Holm correction within each provider over two families: the "
        "six retrieval tests on the 27 headline items and the 55-item subset (as first reported), "
        "and the three tests on all 85 items (added with the Gemini extension); latency has its "
        "own Holm family per family. Differences are G-2 minus G-1; percentages in percentage "
        "points.\n"
    )
    for prov, rows_ in res["paired_g2_minus_g1"].items():
        L.append(f"\n### {'local qwen2.5:3b' if prov == 'local' else 'Gemini 3.6 flash'}\n")
        t = []
        for r in rows_:
            if r["status"] != "ok":
                t.append(
                    [r["subset"], r["metric"], str(r.get("n", "")), r["status"], "", "", "", "", ""]
                )
                continue
            lat = r["metric"] == "latency_s"
            f = (lambda v: f"{v:.2f}") if lat else (lambda v: f"{v * 100:.1f}")
            t.append([r["subset"], r["metric"], str(r["n_pairs"]), f(r["mean_a"]), f(r["mean_b"]),
                      f"{f(r['mean_diff'])} [{f(r['ci_low'])}, {f(r['ci_high'])}]",
                      f"{r['rank_biserial']:.2f}", f"{r['p']:.4f}", f"{r['p_holm']:.4f}"])  # fmt: skip
        L.append(
            mr.md_table(
                [
                    "Items",
                    "Metric",
                    "Pairs",
                    "G-1",
                    "G-2",
                    "Diff [95% CI]",
                    "Rank-biserial r",
                    "p",
                    "p (Holm)",
                ],
                t,
            )
        )
    L.append("\n## Do local and Gemini agree in direction?\n")
    t = []
    for d in res["direction"]:
        lat = d["metric"] == "latency_s"
        f = (lambda v: f"{v:+.2f}") if lat else (lambda v: f"{v * 100:+.1f}")
        t.append([d["subset"], d["metric"], f(d["mean_diff"]["local"]), f(d["mean_diff"]["gemini"]),
                  d["label"]])  # fmt: skip
    L.append(
        mr.md_table(["Items", "Metric (G-2 minus G-1)", "Local", "Gemini", "Same direction?"], t)
    )
    by = {(d["subset"], d["metric"]): d for d in res["direction"]}
    for sub in SUBSETS:
        a1 = by[(sub, "acc@1")]["mean_diff"]
        lt = by[(sub, "latency_s")]["mean_diff"]
        ci_g = by[(sub, "acc@1")]["ci"]["gemini"]
        ci_l = by[(sub, "acc@1")]["ci"]["local"]
        zero_g, zero_l = ci_g[0] <= 0 <= ci_g[1], ci_l[0] <= 0 <= ci_l[1]
        neg = (
            "also negative on gemini-3.6-flash"
            if a1["gemini"] < -1e-12
            else "absent on gemini-3.6-flash"
        )
        both = ", and neither column is distinguishable from zero" if zero_g and zero_l else ""
        L.append(
            f"\n- **{sub}, acc@1:** G-2 minus G-1 is {a1['local'] * 100:+.1f} pp locally "
            f"(95% CI {ci_l[0] * 100:+.1f} to {ci_l[1] * 100:+.1f}, {'includes' if zero_l else 'excludes'} 0) "
            f"and {a1['gemini'] * 100:+.1f} pp on Gemini (95% CI {ci_g[0] * 100:+.1f} to "
            f"{ci_g[1] * 100:+.1f}, {'includes' if zero_g else 'excludes'} 0). The acc@1 drop seen "
            f"locally is {neg}{both}."
        )
        L.append(
            f"- **{sub}, latency:** G-2 minus G-1 is {lt['local']:+.1f} s locally and "
            f"{lt['gemini']:+.1f} s on Gemini ({'same' if (lt['local'] > 0) == (lt['gemini'] > 0) else 'opposite'} direction)."
        )
    if "judge_gemini" in res:
        L += provider_extra.render(res)
    L.append("\n## F2 token optimisation (30-item stratified sample)\n")
    t = []
    for label, d in res["f2"].items():
        if "n" not in d:
            t.append([label, d["run_id"], d["status"], "", "", "", "", ""])
            continue
        t.append([label, d["run_id"], f"{d['status']} ({d['n']} items, {d['failed']} failed)",
                  pc(d["acc@1"]), f"{pc(d['PHR'])} (n={d['PHR_n']})", n0(d["tokens_in"]["mean"]),
                  n0(d["tokens_out"]["mean"]), f"{d['real_tokens_in'] + d['real_tokens_out']:,}"])  # fmt: skip
    L.append(
        mr.md_table(
            [
                "Run",
                "Run id",
                "Status",
                "acc@1",
                "PHR",
                "Tokens in / turn",
                "Tokens out / turn",
                "Real tokens spent (all calls in the run)",
            ],
            t,
        )
    )
    L.append(
        "\nThe Groq F2 baseline (flags off) is an optional confirmation and was **not run**, so the "
        "F2 acceptance rule (final within 2 points of the baseline) is checked on qwen2.5:3b only "
        "(`evaluation/reports/20261212-token-optimisation/summary.md`); on Groq the final "
        "configuration was run and its token cost measured, with no Groq baseline to compare with. "
        "F2 remains provisional on Groq.\n"
    )
    f3 = res["f3"]
    L.append("\n## F3 content review and gold-label check\n")
    L.append(
        "Reviewed by an AI, not a human (`reviewed: true` is reserved for human sign-off); the human spot-check is still open. From `docs/CONTENT_REVIEW.md`:\n"
    )
    L += [f"- {ln}" for ln in f3["content_review_lines"]]
    ov, sb = f3["gold_label_check"]["overall"], f3["gold_label_check"]["subset"]
    L.append(
        "\nIndependent LLM annotation of the gold labels (`evaluation/reports/20261212-gold-label-check/summary.json`):\n"
    )
    t = []
    for scope, d in (("all 85 items", ov), ("27 headline items", sb)):
        for field in ("concepts", "prerequisites"):
            x = d[field]
            t.append([scope, field, str(x["n"]), pc(x["exact_agreement"]), pc(x["any_overlap"]),
                      f"{x['mean_jaccard']:.3f}", f"{x['kappa']:.3f}"])  # fmt: skip
    L.append(
        mr.md_table(
            [
                "Scope",
                "Label",
                "n",
                "Exact agreement",
                "Any overlap",
                "Mean Jaccard",
                "Cohen's kappa",
            ],
            t,
        )
    )
    L.append("\nKappa measures agreement of two LLM passes, not agreement with human experts.\n")
    L += provider_extra.figures_and_missing(res)
    L.append("\n## Threats to validity\n")
    groq_done = provider_extra.groq_done(res)
    g = cols["gemini"]
    tr = {c: g[c]["all85"]["trunc_answers"] for c in CONDS if c in g}
    n85 = {c: g[c]["all85"]["n"] for c in CONDS if c in g}
    L += [
        "- **Three different models, one frozen pipeline.** Local qwen2.5:3b is a 3B model on a 4 GB GPU; Gemini and Groq are large hosted models. Absolute numbers are not comparable across columns; only the direction of the G-2 versus G-1 contrast is.",
        f"- **The Groq column is partial.** Only {groq_done} were run (daily token limit). It takes part in no comparison and no statistic.",
        f"- **Answers cut at the 900-token output limit.** The frozen limit was not raised. On Gemini, answers at the limit over the items run ({', '.join(f'{c} {n85[c]}' for c in tr)}): {', '.join(f'{c} {n}' for c, n in tr.items())}; the supplementary run (answer limit 2000, 27 headline items) shows whether this matters. Retrieval metrics (acc@1, acc@3, PHR) are computed before the answer call and are unaffected; any answer-quality judgement would be.",
        "- **Gemini thinking set to `minimal`** (decision_1, after a dry run at default thinking truncated every answer). Results are for that setting only; at default thinking the model would behave differently.",
        "- **Small n.** 27 headline items, the 55-item seeded subset and the 85-item test set; per-category cells are tiny; CIs are wide and several contrasts are underpowered. The 55 were fixed before any run; the other 30 are their complement (no selection).",
        "- **Same-team graph and labels**; gold labels checked by an LLM annotator, not a human (kappa measures agreement of two LLM passes).",
        "- **Evaluation learner rule** (DEC-085): a new student who answers quick checks with a fixed reply.",
        "- **One subject, one embedding model, one run per cell** (temperature 0.2, no seed; single repeats on the 27 items exist locally only).",
        "- **Judged metrics are secondary.** Locally a weak 3B judge (llama3.2:3b). "
        + (
            "On Gemini a judge from the same model family as the generator (gemini-3.8-flash judging gemini-3.6-flash), which may share its preferences; each judge scores its own provider's answers, so only the direction of G-2 versus G-1 is compared."
            if res.get("judge_gemini", {}).get("status") == "ok"
            else "The Gemini judging failed (thinking level not supported by the judge model, BUG-081) and produced no score; there are no judged Gemini results."
        )
        + " No judge ran on Groq.",
        "- **Cost figures are estimates** from provider-reported tokens and a promotional price valid until 2026-12-31, not invoices; it is not known whether the Gemini key was on the free or paid tier.",
        "- **Replayed calls.** The first 3 G-2 items on Gemini reuse calls from a dry run with identical settings; their latency is that of the original call.",
        "- **No selective re-runs.** Both plan files were committed before any call; no item was added, dropped or re-run selectively; every attempt is in the raw files.",
    ]
    return "\n".join(L) + "\n"


def latest_block(res: dict[str, Any]) -> str:
    cols = res["columns"]
    lines = [
        BEGIN,
        "",
        "**Providers (generated by `evaluation/provider_report.py`):** full report "
        "[20261214-providers/README.md](20261214-providers/README.md) and "
        "[docs/research/PART2_RESULTS_PACK.md](../../docs/research/PART2_RESULTS_PACK.md).\n",
        "| Provider | Condition | Items (status) | acc@1 / PHR on the 27 headline items |",
        "|---|---|---|---|",
    ]
    for prov, label in (
        ("local", "local qwen2.5:3b"),
        ("gemini", "Gemini 3.6 flash"),
        ("groq", "Groq gpt-oss-120b (partial, not part of any comparison)"),
    ):
        for c in CONDS:
            d = cols[prov].get(c)
            if d is None:
                lines.append(f"| {label} | {c} | not run | |")
                continue
            h = d["headline27"]
            val = "n/a" if c == "G-0" else f"{pc(h['acc@1'])} / {pc(h['PHR'])}"
            lines.append(
                f"| {label} | {c} | {d['all85']['n']} of the 85 items ({d['status']}) | {val} (n={h['n']}) |"
            )
    lines += ["", END]
    return "\n".join(lines)


def main() -> int:
    res = build()
    res["figures"] = research_figures.make(res)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(
        json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8"
    )
    md = render(res)
    (OUT / "README.md").write_text(md, encoding="utf-8")
    PACK.parent.mkdir(parents=True, exist_ok=True)
    PACK.write_text(md.replace(f"]({provider_extra.FIG_LINK}", "](figures/"), encoding="utf-8")
    text = LATEST.read_text(encoding="utf-8")
    block = latest_block(res)
    if BEGIN in text:
        a, b = text.index(BEGIN), text.index(END) + len(END)
        text = text[:a] + block + text[b:]
    else:
        text = text.rstrip("\n") + "\n\n" + block + "\n"
    LATEST.write_text(text, encoding="utf-8")
    print(f"wrote {OUT / 'README.md'}, {PACK}, and the providers block of {LATEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
