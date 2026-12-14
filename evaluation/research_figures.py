"""300 dpi figures for the Part 2 results pack, drawn only from the providers report's results.json.

Called by evaluation/provider_report.py after it writes results.json; can also run alone:

    uv run --project apps/api --group eval python evaluation/research_figures.py

Every plotted value is read from evaluation/reports/20261214-providers/results.json (which is
computed from the raw files named in each run's manifest.json, CLAUDE.md §10). Nothing is typed by
hand. The Groq column is partial and takes part in no figure. Colours: three categorical slots of
the dataviz reference palette (validated all-pairs, light mode); values are printed on the marks
because two of the colours sit below 3:1 contrast on white.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
RESULTS = REPO / "evaluation" / "reports" / "20261214-providers" / "results.json"
FIG_DIR = REPO / "docs" / "research" / "figures"
DPI = 300

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, MUTED, GRID = "#191919", "#666666", "#e3e3e3"
PROVIDERS = (("local", "local qwen2.5:3b", BLUE), ("gemini", "Gemini 3.6 flash", ORANGE))
COND_COLOURS = {"G-0": AQUA, "G-1": BLUE, "G-2": ORANGE}
METRICS = ("acc@1", "acc@3", "PHR")
JUDGE_METRICS = ("faithfulness", "answer_relevancy", "answer_correctness")


def _plt() -> Any:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "font.size": 9,
            "axes.edgecolor": MUTED,
            "axes.labelcolor": INK,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "text.color": INK,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "axes.grid.axis": "y",
            "grid.color": GRID,
            "grid.linewidth": 0.6,
            "axes.axisbelow": True,
            "legend.frameon": False,
        }
    )
    return plt


def _bars(
    ax: Any, xs: list[float], vals: list[float | None], w: float, colour: str, label: str
) -> None:
    """Bars with the value printed above; a missing value is written as n/a, never drawn as 0."""
    drawn = [v if v is not None else 0.0 for v in vals]
    bars = ax.bar(xs, drawn, w * 0.92, color=colour, label=label, linewidth=0)
    for b, v in zip(bars, vals, strict=True):
        txt = "n/a" if v is None else f"{v:.1f}"
        y = 0.0 if v is None else v
        ax.annotate(
            txt,
            (b.get_x() + b.get_width() / 2, y),
            xytext=(0, 2),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=7,
            color=INK,
        )


def _pct(v: Any) -> float | None:
    return None if v is None else float(v) * 100


def fig_retrieval(plt: Any, res: dict[str, Any], subset: str, title: str, path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), dpi=DPI, sharey=True)
    for ax, (prov, label, _) in zip(axes, PROVIDERS, strict=True):
        cols = res["columns"][prov]
        conds = [c for c in ("G-1", "G-2") if c in cols]
        w = 0.38
        for k, c in enumerate(conds):
            cell = cols[c][subset]
            _bars(
                ax,
                [i + (k - 0.5) * w for i in range(len(METRICS))],
                [_pct(cell[m]) for m in METRICS],
                w,
                COND_COLOURS[c],
                f"{c} (n={cell['n']})",
            )
        ax.set_xticks(range(len(METRICS)), METRICS)
        ax.set_ylim(0, 125)
        ax.set_title(label, fontsize=9)
        ax.legend(fontsize=7, loc="upper left", ncol=2)
    axes[0].set_ylabel("%")
    fig.suptitle(title, fontsize=10)
    fig.text(
        0.01,
        0.01,
        "G-0 (closed book) has no retrieval, so it has no retrieval metrics. Source: 20261214-providers/results.json",
        fontsize=6,
        color=MUTED,
    )
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def fig_paired(plt: Any, res: dict[str, Any], path: Path) -> None:
    rows = []
    for subset in ("headline27", "all85"):
        for m in METRICS:
            for prov, label, colour in PROVIDERS:
                p = next(
                    (
                        x
                        for x in res["paired_g2_minus_g1"][prov]
                        if x.get("subset") == subset and x.get("metric") == m
                    ),
                    None,
                )
                if p and p.get("status") == "ok":
                    rows.append((f"{m}, {subset}", label, colour, p))
    fig, ax = plt.subplots(figsize=(7.5, 0.32 * len(rows) + 1.2), dpi=DPI)
    for i, (_name, _label, colour, p) in enumerate(rows):
        y = len(rows) - i
        lo, hi = p["ci_low"] * 100, p["ci_high"] * 100
        ax.plot([lo, hi], [y, y], color=colour, linewidth=2)
        ax.plot(p["mean_diff"] * 100, y, "o", color=colour, markersize=5)
        ax.annotate(
            f"{p['mean_diff'] * 100:+.1f} pp, Holm p {p['p_holm']:.3g}, n={p['n_pairs']}",
            (82, y),
            xytext=(0, -3),
            textcoords="offset points",
            fontsize=6.5,
            color=INK,
        )
    ax.set_yticks(
        [len(rows) - i for i in range(len(rows))],
        [f"{n} | {lab}" for n, lab, _, _ in rows],
        fontsize=7,
    )
    ax.axvline(0, color=MUTED, linewidth=0.8)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("G-2 minus G-1, percentage points (bootstrap 95% CI)")
    ax.set_xlim(-45, 140)
    ax.set_xticks(range(-40, 81, 20))
    ax.set_title("GraphRAG (G-2) minus plain RAG (G-1), paired, Wilcoxon with Holm", fontsize=10)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_ablations(plt: Any, res: dict[str, Any], path: Path) -> None:
    ab = res["ablations"]
    conds = ("G-2", "G-3", "G-4", "G-5")
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), dpi=DPI, sharey=True)
    for ax, m in zip(axes, ("acc@1", "PHR"), strict=True):
        w = 0.38
        for k, (prov, label, colour) in enumerate(PROVIDERS):
            vals = [_pct(ab[prov][c][m]) if c in ab.get(prov, {}) else None for c in conds]
            _bars(ax, [i + (k - 0.5) * w for i in range(len(conds))], vals, w, colour, label)
        ax.set_xticks(range(len(conds)), conds)
        ax.set_ylim(0, 125)
        n = ab["gemini"]["G-2"]["n"]
        ax.set_title(f"{m} (ablation subset, {n} items)", fontsize=9)
        ax.legend(fontsize=7, loc="upper left", ncol=2)
    axes[0].set_ylabel("%")
    fig.suptitle(
        "Ablations: G-3 hybrid classifier, G-4 no agentic step, G-5 all F2 flags off", fontsize=10
    )
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_judged(plt: Any, res: dict[str, Any], path: Path) -> None:
    j = res["judge_gemini"]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), dpi=DPI, sharey=True)
    names = {
        "local": f"local answers, {j['local_judge']} judge",
        "gemini": f"Gemini answers, {', '.join(j['judge'])} judge",
    }
    for ax, prov in zip(axes, ("local", "gemini"), strict=True):
        pc = j["per_condition"]["gemini_common" if prov == "gemini" else "local"]
        w = 0.26
        for k, c in enumerate(("G-0", "G-1", "G-2")):
            vals = [
                pc[c][m]["mean"] if m in pc[c] and pc[c][m]["n"] else None for m in JUDGE_METRICS
            ]
            _bars(
                ax,
                [i + (k - 1) * w for i in range(len(JUDGE_METRICS))],
                [None if v is None else v * 100 for v in vals],
                w,
                COND_COLOURS[c],
                c,
            )
        ax.set_xticks(range(len(JUDGE_METRICS)), [m.replace("_", " ") for m in JUDGE_METRICS])
        ax.set_ylim(0, 125)
        ax.set_title(names[prov], fontsize=8)
        ax.legend(fontsize=7, loc="upper left", ncol=3)
    axes[0].set_ylabel("mean score x 100")
    fig.suptitle(
        "Judged metrics (secondary; each judge scores its own provider's answers)", fontsize=10
    )
    fig.text(
        0.01,
        0.01,
        "Faithfulness is undefined for G-0 (no context): n/a. Nulls excluded, counted in the report.",
        fontsize=6,
        color=MUTED,
    )
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def fig_f2(plt: Any, res: dict[str, Any], path: Path) -> None:
    runs = [(k, v) for k, v in res["f2"].items() if v.get("status") == "complete"]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), dpi=DPI)
    colours = [BLUE, ORANGE, AQUA]
    labels = [f"{k} (n={v['n']})" for k, v in runs]
    xs = list(range(len(runs)))
    for i, (_k, v) in enumerate(runs):
        _bars(axes[0], [i], [v["tokens_in"]["mean"] / 1000], 0.6, colours[i], labels[i])
        _bars(axes[1], [i], [_pct(v["acc@1"])], 0.6, colours[i], labels[i])
    axes[0].set_title("Input tokens per turn, mean (thousands)", fontsize=9)
    axes[0].set_ylim(0, max(v["tokens_in"]["mean"] for _k, v in runs) / 1000 * 1.15)
    axes[1].set_title("acc@1 (%)", fontsize=9)
    axes[1].set_ylim(0, 125)
    for ax in axes:
        ax.set_xticks(xs, [""] * len(xs))
    fig.legend(
        *axes[1].get_legend_handles_labels(),
        fontsize=7,
        loc="lower center",
        ncol=3,
        bbox_to_anchor=(0.5, 0.04),
    )
    not_run = [k for k, v in res["f2"].items() if v.get("status") != "complete"]
    fig.suptitle("F2 token optimisation, 30-item stratified sample", fontsize=10)
    note = "qwen2.5:3b baseline and final form the before/after pair."
    if not_run:
        note += (
            " Not run, so not shown: "
            + "; ".join(not_run)
            + ". The Groq final therefore stands alone: no Groq before/after comparison."
        )
    fig.text(0.01, 0.01, note, fontsize=6, color=MUTED)
    fig.tight_layout(rect=(0, 0.12, 1, 1))
    fig.savefig(path)
    plt.close(fig)


FIGURES = (
    ("fig1_retrieval_headline27.png", "Retrieval on the 27 unnamed-prerequisite (headline) items"),
    ("fig2_retrieval_all85.png", "Retrieval on all 85 test items"),
    ("fig3_paired_g2_minus_g1.png", "Paired G-2 minus G-1 with 95% CIs and Holm p"),
    ("fig4_ablations.png", "Ablations G-3, G-4, G-5 against G-2"),
    ("fig5_judged_metrics.png", "Judged metrics by condition, per judge"),
    ("fig6_f2_tokens.png", "F2 token optimisation: tokens and acc@1"),
)


def make(res: dict[str, Any], out: Path = FIG_DIR) -> list[str]:
    plt = _plt()
    out.mkdir(parents=True, exist_ok=True)
    names = [f for f, _ in FIGURES]
    fig_retrieval(plt, res, "headline27", FIGURES[0][1], out / names[0])
    fig_retrieval(plt, res, "all85", FIGURES[1][1], out / names[1])
    fig_paired(plt, res, out / names[2])
    fig_ablations(plt, res, out / names[3])
    if res.get("judge_gemini", {}).get("status") == "ok":
        fig_judged(plt, res, out / names[4])
    else:
        names.remove(names[4])
    fig_f2(plt, res, out / names[-1])
    return names


def main() -> int:
    res = json.loads(RESULTS.read_text(encoding="utf-8"))
    for n in make(res):
        print(FIG_DIR / n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
