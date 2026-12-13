"""Pre-registered analysis of the user study (docs/study/ANALYSIS_PLAN.md).

    uv run --project apps/api --group eval python evaluation/study_stats.py <export.csv> --out <dir>

Reads the anonymised export (Admin -> User study -> Export) and writes `results.json` and
`results.md` with every number the plan names. The plan fixes the tests, the exclusion rules and
the labelling BEFORE any data exists; this file implements it and nothing else. Rows whose
participant id marks them as synthetic or test data are refused unless --allow-synthetic is given,
and then everything written is labelled SYNTHETIC (it exists only to test this code).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

GROUPS = ("adaptive", "baseline")
TARGET_PER_GROUP = 64  # d = 0.5, alpha = 0.05 two-sided, power 0.80 (ANALYSIS_PLAN §5)
SYNTHETIC_PREFIXES = ("synthetic", "test-", "dryrun")
BOOTSTRAP_SEED = 2026


def power_two_sample(d: float, n_a: int, n_b: int, alpha: float = 0.05) -> float:
    """Power of the two-sided two-sample t-test (equal variances) for effect size d."""
    df = n_a + n_b - 2
    if df < 1:
        return float("nan")
    crit = stats.t.ppf(1 - alpha / 2, df)
    nc = d * math.sqrt(n_a * n_b / (n_a + n_b))
    return float(1 - stats.nct.cdf(crit, df, nc) + stats.nct.cdf(-crit, df, nc))


def minimum_detectable_d(n_a: int, n_b: int, power: float = 0.8) -> float | None:
    """Smallest d detected with the given power at the achieved group sizes."""
    if n_a < 2 or n_b < 2:
        return None
    lo, hi = 0.01, 5.0
    if power_two_sample(hi, n_a, n_b) < power:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if power_two_sample(mid, n_a, n_b) < power else (lo, mid)
    return round(hi, 3)


def cohen_d(a: np.ndarray, b: np.ndarray) -> tuple[float, float, float, float]:
    """(Cohen's d with the pooled SD, Hedges' g, 95% CI low, high) for mean(a) - mean(b)."""
    n1, n2 = len(a), len(b)
    pooled = math.sqrt(((n1 - 1) * a.var(ddof=1) + (n2 - 1) * b.var(ddof=1)) / (n1 + n2 - 2))
    d = (a.mean() - b.mean()) / pooled if pooled else float("nan")
    g = d * (1 - 3 / (4 * (n1 + n2) - 9))
    se = math.sqrt((n1 + n2) / (n1 * n2) + d**2 / (2 * (n1 + n2)))  # Hedges & Olkin
    return float(d), float(g), float(d - 1.96 * se), float(d + 1.96 * se)


def apply_exclusions(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The plan's exclusion rules, in order. Withdrawn participants are already absent from the
    export. No rule looks at an outcome other than the existence/definition of the gain."""
    log: dict[str, Any] = {"enrolled": {g: int((df.group == g).sum()) for g in GROUPS}}
    steps = (
        ("E1_missing_pre_or_post", df.pretest.isna() | df.posttest.isna()),
        ("E2_missing_max_score", df.max_score.isna()),
        ("E3_pretest_at_ceiling_gain_undefined", df.pretest >= df.max_score),
    )
    keep = pd.Series(True, index=df.index)
    for name, mask in steps:
        hit = mask & keep
        log[name] = {g: int((hit & (df.group == g)).sum()) for g in GROUPS}
        keep &= ~mask
    out = df[keep].copy()
    log["analysed"] = {g: int((out.group == g).sum()) for g in GROUPS}
    return out, log


def analyse(df: pd.DataFrame, *, allow_synthetic: bool = False) -> dict[str, Any]:
    marked = df.participant.astype(str).str.lower().str.startswith(SYNTHETIC_PREFIXES)
    if marked.any() and not allow_synthetic:
        raise SystemExit(
            f"{int(marked.sum())} row(s) are marked synthetic/test data; refusing (ANALYSIS_PLAN §7)."
        )
    if df.participant.duplicated().any():
        raise SystemExit("duplicate participant ids in the export; refusing.")
    unknown = set(df.group) - set(GROUPS)
    if unknown:
        raise SystemExit(f"unknown group value(s) {sorted(unknown)}; refusing.")

    work, exclusions = apply_exclusions(df)
    work["g"] = (work.posttest - work.pretest) / (work.max_score - work.pretest)
    a = work.loc[work.group == "adaptive", "g"].to_numpy(float)
    b = work.loc[work.group == "baseline", "g"].to_numpy(float)
    n_a, n_b = len(a), len(b)
    res: dict[str, Any] = {
        "synthetic": bool(marked.any()),
        "exclusions": exclusions,
        "n": {"adaptive": n_a, "baseline": n_b},
        "status": ("confirmatory" if min(n_a, n_b) >= TARGET_PER_GROUP else "pilot / underpowered"),
        "target_per_group": TARGET_PER_GROUP,
    }

    enrolled = exclusions["enrolled"]
    done = {
        g: int(((df.group == g) & df.pretest.notna() & df.posttest.notna()).sum()) for g in GROUPS
    }
    table = [
        [done["adaptive"], enrolled["adaptive"] - done["adaptive"]],
        [done["baseline"], enrolled["baseline"] - done["baseline"]],
    ]
    res["completion"] = {
        "completed": done,
        "rate": {g: (done[g] / enrolled[g] if enrolled[g] else None) for g in GROUPS},
        "differential_attrition_fisher_p": float(stats.fisher_exact(table)[1])
        if all(enrolled.values())
        else None,
    }
    if n_a < 2 or n_b < 2:
        res["primary"] = None
        res["note"] = "fewer than 2 analysable participants in a group: no tests were run"
        return res

    pa = work.loc[work.group == "adaptive", "pretest"].to_numpy(float)
    pb = work.loc[work.group == "baseline", "pretest"].to_numpy(float)
    pre_t = stats.ttest_ind(pa, pb, equal_var=False)
    res["baseline_equivalence"] = {
        "pretest_mean": {"adaptive": float(pa.mean()), "baseline": float(pb.mean())},
        "welch_p": float(pre_t.pvalue),
        "cohen_d": cohen_d(pa, pb)[0],
    }

    welch = stats.ttest_ind(a, b, equal_var=False)
    ci = welch.confidence_interval(0.95)
    mwu = stats.mannwhitneyu(a, b, alternative="two-sided")
    d, hedges, d_lo, d_hi = cohen_d(a, b)
    res["primary"] = {
        "outcome": "normalised gain g = (post - pre) / (max - pre)",
        "mean": {"adaptive": float(a.mean()), "baseline": float(b.mean())},
        "sd": {"adaptive": float(a.std(ddof=1)), "baseline": float(b.std(ddof=1))},
        "median": {"adaptive": float(np.median(a)), "baseline": float(np.median(b))},
        "difference": float(a.mean() - b.mean()),
        "difference_ci95": [float(ci.low), float(ci.high)],
        "welch_t": float(welch.statistic),
        "welch_df": float(welch.df),
        "welch_p": float(welch.pvalue),
        "mann_whitney_u": float(mwu.statistic),
        "mann_whitney_p": float(mwu.pvalue),
        "rank_biserial": float(2 * mwu.statistic / (n_a * n_b) - 1),
        "cohen_d": d,
        "hedges_g": hedges,
        "cohen_d_ci95": [d_lo, d_hi],
        "tests_agree_at_0.05": bool((welch.pvalue < 0.05) == (mwu.pvalue < 0.05)),
    }

    # Sensitivity: ANCOVA, post-test score on group with the pre-test as covariate.
    x = np.column_stack(
        [
            np.ones(len(work)),
            (work.group == "adaptive").to_numpy(float),
            work.pretest.to_numpy(float),
        ]
    )
    y = work.posttest.to_numpy(float)
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    resid = y - x @ beta
    dof = len(y) - x.shape[1]
    if dof > 0:
        cov = (resid @ resid / dof) * np.linalg.pinv(x.T @ x)
        t_stat = beta[1] / math.sqrt(cov[1, 1])
        res["sensitivity_ancova"] = {
            "adaptive_minus_baseline_posttest_points": float(beta[1]),
            "t": float(t_stat),
            "p": float(2 * stats.t.sf(abs(t_stat), dof)),
        }

    res["power"] = {
        "power_to_detect_d_0.5_at_achieved_n": power_two_sample(0.5, n_a, n_b),
        "minimum_detectable_d_at_80pct_power": minimum_detectable_d(n_a, n_b),
    }

    engagement = [
        c
        for c in (
            "quizzes_taken",
            "tutor_questions",
            "recommendations_shown",
            "recommendations_clicked",
            "recommendations_completed",
            "active_days",
        )
        if c in work
    ]
    res["engagement_median_exploratory"] = (
        {g: {c: float(work.loc[work.group == g, c].median()) for c in engagement} for g in GROUPS}
        if engagement
        else {}
    )
    return res


def to_markdown(res: dict[str, Any]) -> str:
    lines = []
    if res["synthetic"]:
        lines += ["**SYNTHETIC DATA: pipeline check only. Never report these numbers.**", ""]
    lines += [
        f"Status: **{res['status']}** (target {res['target_per_group']} analysed per group).",
        "",
    ]
    ex = res["exclusions"]
    lines += ["| Step | adaptive | baseline |", "|---|---|---|"]
    for k, v in ex.items():
        lines.append(f"| {k} | {v['adaptive']} | {v['baseline']} |" if isinstance(v, dict) else "")
    p = res.get("primary")
    if not p:
        return "\n".join([*lines, "", res.get("note", "No primary analysis.")]) + "\n"
    f = lambda v: f"{v:.4f}"  # noqa: E731
    lines += [
        "",
        "| Primary outcome: normalised gain | value |",
        "|---|---|",
        f"| mean (SD), adaptive | {f(p['mean']['adaptive'])} ({f(p['sd']['adaptive'])}) |",
        f"| mean (SD), baseline | {f(p['mean']['baseline'])} ({f(p['sd']['baseline'])}) |",
        f"| difference, 95% CI | {f(p['difference'])} [{f(p['difference_ci95'][0])}, {f(p['difference_ci95'][1])}] |",
        f"| Welch t (df), p | {f(p['welch_t'])} ({p['welch_df']:.1f}), {f(p['welch_p'])} |",
        f"| Mann-Whitney U, p | {p['mann_whitney_u']:.1f}, {f(p['mann_whitney_p'])} |",
        f"| Cohen's d, 95% CI | {f(p['cohen_d'])} [{f(p['cohen_d_ci95'][0])}, {f(p['cohen_d_ci95'][1])}] |",
        f"| Hedges' g | {f(p['hedges_g'])} |",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("csv", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--allow-synthetic", action="store_true")
    args = ap.parse_args()
    res = analyse(pd.read_csv(args.csv), allow_synthetic=args.allow_synthetic)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    (args.out / "results.md").write_text(to_markdown(res), encoding="utf-8")
    print(to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
