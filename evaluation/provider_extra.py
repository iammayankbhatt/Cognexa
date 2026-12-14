"""Sections of the provider report for the extra Gemini batch (plan 20261214-gemini-extra-plan.json).

Called by evaluation/provider_report.py; reads raw files only. Sections: judged metrics (Gemini
answers judged by gemini-3.8-flash beside the local judging), the supplementary answer-limit
sensitivity run, the Gemini ablations (if run) and the spend per step.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from evaluation import cost_cap, stats
from evaluation import matrix_report as mr

REPORTS = mr.REPORTS
JUDGE_METRICS = ("faithfulness", "answer_relevancy", "answer_correctness")
LOCAL_JUDGE = "20261213-judge"
GEM_JUDGES = (
    "20261214-gx-judge-h27",
    "20261214-gx-judge-rest",
    "20261214-gx-judge2-h27",
    "20261214-gx-judge2-rest",
)
PLAN = REPORTS / "20261214-gemini-extra-plan.json"
CAP = json.loads((REPORTS / "20261214-gemini-plan.json").read_text("utf-8"))["pricing"]
STEPS = {
    "main batch: G-2, G-1, G-0 on 55 items (and both dry runs)": "-gemini-g",
    "1. extension to the other 30 items": "-gx-ext-",
    "2. judge, thinking minimal (failed, BUG-081, refused calls not billed)": "-gx-judge-",
    "2. judge check, 2 answers, thinking low": "-gx-jcheck",
    "3. supplementary answer-limit run": "-gx-supp-",
    "4. ablations G-3, G-4, G-5": "-gx-g",
    "2a. judge re-run, 27 headline items, thinking low": "-gx-judge2-h27",
    "2b. judge re-run, the other 58 items, thinking low": "-gx-judge2-rest",
}


def _rows(run_id: str) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    p = REPORTS / run_id
    man = (
        json.loads((p / "manifest.json").read_text("utf-8"))
        if (p / "manifest.json").exists()
        else None
    )
    return mr.read_jsonl(p / "raw" / "judge.jsonl"), man


def _by_cond(rows: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(str(r["condition"]), {})[str(r["item_id"])] = r
    return out


def judge_section() -> dict[str, Any]:
    local_rows, local_man = _rows(LOCAL_JUDGE)
    gem_rows: list[dict[str, Any]] = []
    gem_mans = {}
    failed: dict[str, Any] = {}
    for rid in GEM_JUDGES:
        rows, man = _rows(rid)
        if man and str(man.get("status", "")).startswith("failed"):
            # kept in the raw files, excluded from every result (BUG-081)
            failed[rid] = {"status": man["status"], "records": len(rows),
                           "notes": [n.get("what") for n in man.get("post_hoc_notes", [])]}  # fmt: skip
            continue
        gem_rows += rows
        if man:
            gem_mans[rid] = man
    if not gem_rows:
        return {"status": "failed" if failed else "not run", "failed_runs": failed}
    gem, loc = _by_cond(gem_rows), _by_cond(local_rows)
    items = sorted({i for c in gem.values() for i in c})
    common = sorted(set(items) & {i for c in loc.values() for i in c})
    per: dict[str, Any] = {}
    for who, data, ids in (
        ("gemini", gem, items),
        ("local", loc, common),
        ("gemini_common", gem, common),
    ):
        per[who] = {}
        for cond, recs in sorted(data.items()):
            sel = [recs[i] for i in ids if i in recs]
            per[who][cond] = {"n_records": len(sel)}
            for m in JUDGE_METRICS:
                if cond == "G-0" and m == "faithfulness":
                    continue
                vals = [r[m] for r in sel if r.get(m) is not None]
                lo, hi = stats.bootstrap_ci(vals) if vals else (None, None)
                per[who][cond][m] = {"n": len(vals), "n_null": sum(1 for r in sel if r.get(m) is None),
                                     "mean": sum(vals) / len(vals) if vals else None, "ci": [lo, hi]}  # fmt: skip
    paired: dict[str, list[dict[str, Any]]] = {}
    for who, data, ids in (("gemini", gem, items), ("local", loc, common)):
        rows = []
        for m in JUDGE_METRICS:
            g1, g2 = data.get("G-1", {}), data.get("G-2", {})
            ok = [
                i
                for i in ids
                if i in g1 and i in g2 and g1[i].get(m) is not None and g2[i].get(m) is not None
            ]
            if len(ok) < 5:
                rows.append({"metric": m, "n_pairs": len(ok), "status": "too few pairs"})
                continue
            pr = stats.paired([g1[i][m] for i in ok], [g2[i][m] for i in ok])
            rows.append({"metric": m, "n_pairs": len(ok), "mean_g1": pr.mean_a, "mean_g2": pr.mean_b,
                         "mean_diff": pr.mean_diff, "ci": [pr.ci_low, pr.ci_high], "p": pr.p_value,
                         "rank_biserial": pr.rank_biserial, "status": "ok"})  # fmt: skip
        okr = [r for r in rows if r["status"] == "ok"]
        for r, p in zip(okr, stats.holm([r["p"] for r in okr]), strict=True):
            r["p_holm"] = p
        paired[who] = rows
    judges = sorted({m.get("judge") for m in gem_mans.values()})

    def unscorable(rows: list[dict[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        tot_null = tot = 0
        for m in JUDGE_METRICS:
            app = [r for r in rows if m in r]  # faithfulness is not computed for G-0
            n_null = sum(1 for r in app if r.get(m) is None)
            out[m] = {"null": n_null, "n": len(app), "rate": n_null / len(app) if app else None}
            tot_null, tot = tot_null + n_null, tot + len(app)
        out["all"] = {"null": tot_null, "n": tot, "rate": tot_null / tot if tot else None}
        return out

    direction = []
    pg = {r["metric"]: r for r in paired.get("gemini", []) if r["status"] == "ok"}
    pl = {r["metric"]: r for r in paired.get("local", []) if r["status"] == "ok"}
    for m in JUDGE_METRICS:
        if m in pg and m in pl:
            sg, sl = pg[m]["mean_diff"], pl[m]["mean_diff"]
            sign = [1 if v > 1e-12 else -1 if v < -1e-12 else 0 for v in (sl, sg)]
            label = ("yes" if sign[0] == sign[1] != 0 else
                     "no (opposite)" if sign[0] * sign[1] < 0 else "one side shows no difference")  # fmt: skip
            direction.append({"metric": m, "local": sl, "gemini": sg, "label": label,
                              "ci_local": pl[m]["ci"], "ci_gemini": pg[m]["ci"]})  # fmt: skip
    return {
        "status": "ok", "judge": judges, "local_judge": (local_man or {}).get("judge"),
        "unscorable": {"gemini": unscorable(gem_rows), "local": unscorable(local_rows)},
        "direction": direction,
        "items_judged_gemini": len(items), "items_common_with_local": len(common),
        "manifests": {rid: {k: m.get(k) for k in ("status", "records", "items_judged", "null_scores",
                                                  "thinking_level", "judge_embeddings", "cost")}
                      for rid, m in gem_mans.items()},
        "per_condition": per, "paired_g2_minus_g1": paired, "failed_runs": failed,
    }  # fmt: skip


def supplementary_section(gem: dict[str, Any], cell: Any) -> dict[str, Any]:
    runs = mr.load_runs()
    supp = {r["manifest"]["condition"]: r for r in runs.values() if r["cfg"].get("supplementary")}
    if not supp:
        return {"status": "not run"}
    out: dict[str, Any] = {"status": "ok", "conditions": {}}
    for c in ("G-0", "G-1", "G-2"):
        if c not in supp or c not in gem:
            continue
        ids = set(supp[c]["items"]) & mr.HEADLINE
        a, b = cell(gem[c], ids), cell(supp[c], ids)
        out["conditions"][c] = {
            "run_id": supp[c]["manifest"]["run_id"], "status": supp[c]["manifest"].get("status"),
            "n": b["n"], "answer_limit_main": 900,
            "answer_limit_supp": (supp[c]["manifest"].get("max_tokens") or {}).get("answer"),
            "trunc_main": a["trunc_answers"], "trunc_supp": b["trunc_answers"],
            "tokens_out_mean_main": a["tokens_out"]["mean"], "tokens_out_mean_supp": b["tokens_out"]["mean"],
            **{f"{m}_main": a[m] for m in ("acc@1", "acc@3", "PHR")},
            **{f"{m}_supp": b[m] for m in ("acc@1", "acc@3", "PHR")},
            "cost": (supp[c]["manifest"].get("cost") or {}).get("this_run"),
        }  # fmt: skip
    fam = mr.paired_family(
        "supp", [("G-1", "G-2", m, mr.HEADLINE) for m in ("acc@1", "acc@3", "PHR")], supp
    )
    out["paired_g2_minus_g1_supp"] = fam
    return out


def ablation_section(gem: dict[str, Any], local_runs: dict[str, Any], cell: Any) -> dict[str, Any]:
    runs = mr.load_runs()
    abl = {
        r["manifest"]["condition"]: r
        for r in runs.values()
        if r["key"] in ("gx-g3", "gx-g4", "gx-g5")
    }
    if not abl:
        return {"status": "not run (budget)"}
    by = {**abl, "G-2": gem["G-2"]}
    rows = {c: cell(r, mr.ABLATION) for c, r in by.items()}
    fam = mr.paired_family(
        "abl",
        [(a, "G-2", m, mr.ABLATION) for a in sorted(abl) for m in ("acc@1", "acc@3", "PHR")],
        by,
    )
    loc = {c: cell(r, mr.ABLATION) for c, r in local_runs.items()}
    return {"status": "ok", "gemini": rows, "local": loc, "paired_vs_g2": fam,
            "runs": {c: (r["manifest"]["run_id"], r["manifest"].get("status")) for c, r in abl.items()}}  # fmt: skip


def spend() -> dict[str, Any]:
    out = {}
    for label, group in STEPS.items():
        s = cost_cap.status(REPORTS, {**CAP, "group": group, "cap_inr": 0})
        out[label] = {
            "inr": s["inr"],
            "usd": s["usd"],
            "tokens_in": s["tokens_in"],
            "tokens_out": s["tokens_out"],
        }

    def tot(group: str) -> dict[str, Any]:
        st = cost_cap.status(REPORTS, {**CAP, "group": group, "cap_inr": 0})
        return {k: st[k] for k in ("inr", "usd", "tokens_in", "tokens_out")}

    gx, j2 = tot("-gx-"), tot("-gx-judge2")
    out["extra batch total, cap Rs 180 (steps 1 to 4 and the check)"] = {
        k: round(gx[k] - j2[k], 4) for k in gx
    }
    out["judging re-run total, cap Rs 150"] = j2
    out["all Gemini work"] = {k: round(gx[k] + out[next(iter(STEPS))][k], 4) for k in gx}
    return out


def _f(v: Any, pct: bool = False) -> str:
    return mr.fmt(v, pct) if pct else mr.fmt(v, nd=3)


def render(res: dict[str, Any]) -> list[str]:
    L: list[str] = []
    j = res["judge_gemini"]
    L.append("\n## Judged metrics (RAGAs-style): Gemini answers judged by gemini-3.8-flash\n")
    for rid, f in (j.get("failed_runs") or {}).items():
        L.append(f"- **{rid}: {f['status']}** ({f['records']} records kept in the raw file, excluded "
                 f"from every result). {' '.join(x for x in f['notes'] if x)}")  # fmt: skip
    if j.get("failed_runs"):
        L.append("")
    if j["status"] != "ok":
        L.append(
            "No Gemini judged scores: "
            + ("every judge run failed (above)." if j["status"] == "failed" else "not run.")
            + "\n"
        )
    else:
        L.append(
            f"Judge: {', '.join(j['judge'])} (thinking level {', '.join(sorted({str(m.get('thinking_level')) for m in j['manifests'].values()}))}), embeddings local nomic-embed-text, "
            f"the same three single-call metrics as the local judging (`evaluation/judge_metrics.py`). "
            f"Gemini items judged: {j['items_judged_gemini']} (27 headline first, then `judge_order`); "
            f"the local judge ({j['local_judge']}) judged the local answers. The two judges score "
            "different answers (each provider's own), so the comparison is of the G-2 versus G-1 "
            "direction under each, not of absolute scores. A null score is an unscorable judge reply, "
            "counted and never replaced.\n"
        )
        t = []
        for who, label in (("gemini", "Gemini answers, gemini-3.8-flash judge (all judged items)"),
                           ("gemini_common", "Gemini answers, same items as local"),
                           ("local", "local answers, llama3.2:3b judge (same items)")):  # fmt: skip
            for cond, d in j["per_condition"][who].items():
                cells = []
                for m in JUDGE_METRICS:
                    x = d.get(m)
                    cells.append(
                        "n/a" if x is None else f"{_f(x['mean'])} (n={x['n']}, null {x['n_null']})"
                    )
                t.append([label, cond, str(d["n_records"]), *cells])
        L.append(
            mr.md_table(
                [
                    "Answers and judge",
                    "Cond.",
                    "Records",
                    "Faithfulness",
                    "Answer relevancy",
                    "Answer correctness",
                ],
                t,
            )
        )
        L.append(
            "\nPaired G-2 minus G-1 (Wilcoxon, rank-biserial r, bootstrap 95% CI, Holm over the three metrics per judge):\n"
        )
        t = []
        for who, rows in j["paired_g2_minus_g1"].items():
            for r in rows:
                if r["status"] != "ok":
                    t.append([who, r["metric"], str(r["n_pairs"]), r["status"], "", "", "", ""])
                    continue
                t.append([who, r["metric"], str(r["n_pairs"]), _f(r["mean_g1"]), _f(r["mean_g2"]),
                          f"{r['mean_diff']:+.3f} [{r['ci'][0]:+.3f}, {r['ci'][1]:+.3f}]",
                          f"{r['rank_biserial']:.2f}", f"{r['p']:.4f} / {r['p_holm']:.4f}"])  # fmt: skip
        L.append(
            mr.md_table(
                [
                    "Judge",
                    "Metric",
                    "Pairs",
                    "G-1",
                    "G-2",
                    "Diff [95% CI]",
                    "Rank-biserial r",
                    "p / p (Holm)",
                ],
                t,
            )
        )
        nulls = {rid: m.get("null_scores") for rid, m in j["manifests"].items()}
        L.append(f"\nUnscorable (null) scores per judge run: {json.dumps(nulls)}. Judge run status: "
                 + ", ".join(f"{rid} {m.get('status')}" for rid, m in j["manifests"].items()) + ".\n")  # fmt: skip
        L.append("\nUnscorable scores, all judged records (a null is an unusable judge reply):\n")
        t = []
        for who, label in (
            ("gemini", "gemini-3.8-flash on Gemini answers"),
            ("local", "llama3.2:3b on local answers"),
        ):
            u = j["unscorable"][who]
            t.append(
                [
                    label,
                    *[
                        f"{u[m]['null']} / {u[m]['n']} ({mr.fmt(u[m]['rate'], True)})"
                        for m in (*JUDGE_METRICS, "all")
                    ],
                ]
            )
        L.append(
            mr.md_table(
                ["Judge", "Faithfulness", "Answer relevancy", "Answer correctness", "All scores"], t
            )
        )
        if j["direction"]:
            L.append("\nDo the two judged comparisons agree in direction (G-2 minus G-1)?\n")
            t = [[d["metric"], f"{d['local']:+.3f} [{d['ci_local'][0]:+.3f}, {d['ci_local'][1]:+.3f}]",
                  f"{d['gemini']:+.3f} [{d['ci_gemini'][0]:+.3f}, {d['ci_gemini'][1]:+.3f}]", d["label"]]
                 for d in j["direction"]]  # fmt: skip
            L.append(
                mr.md_table(
                    [
                        "Metric",
                        "Local judge (diff [95% CI])",
                        "Gemini judge (diff [95% CI])",
                        "Same direction?",
                    ],
                    t,
                )
            )
    s = res["supplementary"]
    L.append(
        "\n## Supplementary sensitivity run (not a replacement): answer limit 2000 on the 27 headline items\n"
    )
    if s["status"] != "ok":
        L.append("Not run.\n")
    else:
        t = []
        for c, d in s["conditions"].items():
            t.append([c, d["run_id"], str(d["status"]), str(d["n"]), f"{d['trunc_main']} / {d['trunc_supp']}",
                      f"{mr.fmt(d['tokens_out_mean_main'], nd=0)} / {mr.fmt(d['tokens_out_mean_supp'], nd=0)}",
                      f"{mr.fmt(d['acc@1_main'], True)} / {mr.fmt(d['acc@1_supp'], True)}",
                      f"{mr.fmt(d['PHR_main'], True)} / {mr.fmt(d['PHR_supp'], True)}"])  # fmt: skip
        L.append(
            mr.md_table(
                [
                    "Cond.",
                    "Run",
                    "Status",
                    "n",
                    "Answers at the limit (900 main / 2000 supp)",
                    "Tokens out per item (main / supp)",
                    "acc@1 (main / supp)",
                    "PHR (main / supp)",
                ],
                t,
            )
        )
        L.append(
            "\nPaired G-2 minus G-1 in the supplementary runs (27 headline items, Holm over the three):\n"
        )
        t = [[r["metric"], str(r.get("n_pairs", "")), f"{r['mean_diff'] * 100:+.1f} [{r['ci_low'] * 100:+.1f}, {r['ci_high'] * 100:+.1f}]",
              f"{r['rank_biserial']:.2f}", f"{r['p']:.4f} / {r['p_holm']:.4f}"] if r["status"] == "ok" else
             [r["metric"], str(r.get("n", "")), r["status"], "", ""] for r in s["paired_g2_minus_g1_supp"]]  # fmt: skip
        L.append(
            mr.md_table(
                ["Metric", "Pairs", "Diff pp [95% CI]", "Rank-biserial r", "p / p (Holm)"], t
            )
        )
        L.append("\nRetrieval (classifier, controller) is decided before the answer call, so acc@1, acc@3 and "
                 "PHR can differ from the main run only through the quick-check continuation turn; the "
                 "answer limit changes answer length and truncation.\n")  # fmt: skip
    a = res["ablations"]
    L.append("\n## Gemini ablations (50-item subset)\n")
    if a["status"] != "ok":
        L.append(f"{a['status'].capitalize()}.\n")
    else:
        t = []
        for prov, rows in (("Gemini", a["gemini"]), ("local", a["local"])):
            for c in sorted(rows):
                r = rows[c]
                t.append(
                    [
                        prov,
                        c,
                        str(r["n"]),
                        mr.fmt(r["acc@1"], True),
                        mr.fmt(r["acc@3"], True),
                        mr.fmt(r["PHR"], True),
                        str(r["failed"]),
                    ]
                )
        L.append(mr.md_table(["Provider", "Cond.", "n", "acc@1", "acc@3", "PHR", "Failed"], t))
        t = [[f"{r['a']} vs G-2", r["metric"], str(r.get("n_pairs", r.get("n", ""))),
              f"{r['mean_diff'] * 100:+.1f} [{r['ci_low'] * 100:+.1f}, {r['ci_high'] * 100:+.1f}]" if r["status"] == "ok" else r["status"],
              f"{r['p']:.4f} / {r['p_holm']:.4f}" if r["status"] == "ok" else ""] for r in a["paired_vs_g2"]]  # fmt: skip
        L.append("\nG-2 minus the ablation (pp), Holm over the family:\n")
        L.append(mr.md_table(["Contrast", "Metric", "Pairs", "Diff [95% CI]", "p / p (Holm)"], t))
    L.append("\n## Gemini spend per step\n")
    t = [
        [k, f"Rs {v['inr']:.2f}", f"${v['usd']:.3f}", f"{v['tokens_in']:,}", f"{v['tokens_out']:,}"]
        for k, v in res["spend"].items()
    ]
    L.append(mr.md_table(["Step", "INR", "USD", "Tokens in", "Tokens out"], t))
    L.append("\nEstimated from provider-reported tokens of non-replayed calls at the recorded price "
             "($0.75 / $3.75 per 1M, Rs 92.4 per dollar); embedding calls not counted; not an invoice.\n")  # fmt: skip
    return L


def build(gem: dict[str, Any], local_ablation_runs: dict[str, Any], cell: Any) -> dict[str, Any]:
    return {"judge_gemini": judge_section(), "supplementary": supplementary_section(gem, cell),
            "ablations": ablation_section(gem, local_ablation_runs, cell), "spend": spend(),
            "extra_plan": str(PLAN.relative_to(mr.REPO)).replace("\\", "/") if PLAN.exists() else None}  # fmt: skip


def path_ok(p: Path) -> bool:
    return p.exists()


def groq_done(res: dict[str, Any]) -> str:
    """What actually ran on Groq, read from results.json (never typed by hand)."""
    f2 = next((v for k, v in res["f2"].items() if k.startswith("Groq F2 final")), {})
    parts = [f"F2 final {f2.get('n', 0)}/30 items"] if f2 else []
    for c in ("G-2", "G-1", "G-0"):
        d = res["columns"]["groq"].get(c)
        parts.append(f"{c} {d['all55']['n'] if d else 0}/55 items")
    return ", ".join(parts)


# Relative to evaluation/reports/20261214-providers/README.md; provider_report rewrites it for the pack.
FIG_LINK = "../../../docs/research/figures/"

FIGURE_CAPTIONS = {
    "fig1_retrieval_headline27.png": "Retrieval (acc@1, acc@3, PHR) on the 27 headline items, local and Gemini, G-1 and G-2.",
    "fig2_retrieval_all85.png": "The same on all 85 items.",
    "fig3_paired_g2_minus_g1.png": "Paired G-2 minus G-1 with bootstrap 95% CIs and Holm-adjusted p.",
    "fig4_ablations.png": "Ablations G-3, G-4, G-5 against G-2 on the 50-item subset.",
    "fig5_judged_metrics.png": "Judged metrics per condition, each judge on its own provider's answers.",
    "fig6_f2_tokens.png": "F2 token optimisation: input tokens and acc@1 (qwen2.5:3b before/after; Groq final alone).",
}


def figures_and_missing(res: dict[str, Any]) -> list[str]:
    L = ["\n## Figures (300 dpi)\n"]
    L.append(
        "Drawn by `evaluation/research_figures.py` from this report's `results.json` only; "
        "regenerated with the report. Groq takes part in no figure except its F2 final, shown alone.\n"
    )
    for f in res.get("figures", []):
        L.append(f"- [{f}]({FIG_LINK}{f}): {FIGURE_CAPTIONS.get(f, '')}")
    f2b = next((v for k, v in res["f2"].items() if k.startswith("Groq F2 baseline")), {})
    j = res.get("judge_gemini", {})
    L += [
        "\n## Readings we do not have\n",
        "Each line is a reading the project plan foresaw that does not exist, and why. None of them is estimated or filled in anywhere.\n",
        "- **User study: not run (future work).** Owner decision, 2026-12-14. No learning-gain, usability or satisfaction data exist. The study kit in `docs/study/` is prepared, not executed; no participant data were collected or simulated.",
        f"- **Groq: partial only.** What ran: {groq_done(res)} (stopped at the free tier's daily token limit; the owner stopped the batch). No Groq comparison, statistic or judged score exists.",
        f"- **Groq F2 baseline (flags off): {f2b.get('status', 'not run')}.** So there is no before/after token or accuracy reading on Groq; the F2 flags are accepted on the qwen2.5:3b before/after only (provisional).",
        "- **No judge ran on Groq answers**; judged metrics exist for local (llama3.2:3b) and Gemini (gemini-3.8-flash) answers only."
        + ("" if j.get("status") == "ok" else " The Gemini judging produced no score."),
        "- **Repeats (run-to-run variance) are local only.** G-1 and G-2 were repeated on the 27 headline items with qwen2.5:3b; no Gemini repeats.",
        "- **Prompt-injection suite, history check and short-answer grader agreement are local only** (qwen2.5:3b, llama3.2:3b); not run on Gemini or Groq.",
        "- **Gemini at its default thinking level** was not measured (the dry run truncated every answer and is excluded, decision_1).",
        "- **No second subject (LIM-045, future work).** Subject-agnostic design is exercised on DSA only; no cross-subject reading.",
        "- **No human gold labels.** Gold labels were checked by an independent LLM pass (kappa between two LLM passes); the team's content sign-off has no per-item record (DEC-094).",
        "- **Provider prompt-caching savings** were not measured as a reading (no batch on a provider that reports cached tokens beyond the partial Groq day).",
        "- **No production usage data** (live traffic, retention) are reported; the live app was checked by hand only.",
    ]
    return L
