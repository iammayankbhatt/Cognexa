"""F2 token-optimisation report: compares token-profile runs with their baseline.

Every number in the rendered summary is computed here from the runs' raw files
(raw/items.jsonl, raw/calls.jsonl) and each row links to them. Nothing is typed in by hand.

Comparisons use only the items that finished in BOTH the run and its baseline, so a partial run
is compared fairly; the item count is printed beside every row.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from evaluation.token_stats import accept, latest_items, summarise_run

ROLES = ("classifier", "controller", "answer")
NA = "n/a"


@dataclass(frozen=True)
class Run:
    label: str
    run_id: str
    manifest: Mapping[str, Any]
    items: Sequence[Mapping[str, Any]]  # every attempt, as written
    calls: Sequence[Mapping[str, Any]]


def finished(run: Run) -> dict[str, Mapping[str, Any]]:
    return {k: r for k, r in latest_items(run.items).items() if not r.get("error")}


def summarise_on(run: Run, ids: set[str]) -> dict[str, Any]:
    rows = [r for k, r in finished(run).items() if k in ids]
    return summarise_run(rows, run.calls)


def compare(run: Run, baseline: Run, tolerance_pp: float = 2.0) -> dict[str, Any]:
    """Run vs baseline on the items both finished: both summaries plus the acceptance check."""
    ids = set(finished(run)) & set(finished(baseline))
    cand = summarise_on(run, ids)
    base = summarise_on(baseline, ids)
    return {
        "items_compared": len(ids),
        "baseline": base,
        "candidate": cand,
        "acceptance": accept(base, cand, tolerance_pp),
        "token_change": {role: _change(base, cand, role) for role in (*ROLES, "total")},
    }


def _mean(summary: Mapping[str, Any], role: str, field: str = "tokens_in") -> float | None:
    if role == "total":
        value = summary[field]["mean"]
    else:
        by_role = summary["by_role"].get(role)
        value = by_role[field]["mean"] if by_role else None
    return float(value) if value is not None else None


def _change(base: Mapping[str, Any], cand: Mapping[str, Any], role: str) -> dict[str, Any]:
    b, c = _mean(base, role), _mean(cand, role)
    pct = None if not b or c is None else round((c - b) / b * 100, 1)
    return {"baseline_in": b, "candidate_in": c, "change_pct": pct}


# ------------------------------------------------------------------ rendering


def _f(value: float | None, digits: int = 0) -> str:
    if value is None:
        return NA
    return f"{value:,.{digits}f}"


def _pct(rate: float | None) -> str:
    return NA if rate is None else f"{rate * 100:.1f}%"


def _stat(desc: Mapping[str, Any]) -> str:
    return f"{_f(desc['mean'])} / {_f(desc['median'])} / {_f(desc['p95'])}"


def _links(run_id: str) -> str:
    return (
        f"[items](../{run_id}/raw/items.jsonl) · [calls](../{run_id}/raw/calls.jsonl) · "
        f"[manifest](../{run_id}/manifest.json)"
    )


def token_table(runs: Sequence[Run]) -> list[str]:
    """Per-turn tokens and latency of each run on its own finished items."""
    out = [
        "| Configuration | Items | Input tokens / turn (mean / median / p95) | "
        "Output tokens / turn (mean / median / p95) | Cached input (mean) | "
        "Latency ms (mean / median / p95) | Raw files |",
        "|---|---|---|---|---|---|---|",
    ]
    for run in runs:
        s = summarise_on(run, set(finished(run)))
        out.append(
            f"| {run.label} | {s['items']} | {_stat(s['tokens_in'])} | {_stat(s['tokens_out'])} | "
            f"{_f(s['cached_tokens']['mean'])} | {_stat(s['latency_ms'])} | {_links(run.run_id)} |"
        )
    return out


def role_table(runs: Sequence[Run]) -> list[str]:
    out = [
        "| Configuration | Classifier in | Controller in | Answer in | "
        "Answer out (incl. reasoning) |",
        "|---|---|---|---|---|",
    ]
    for run in runs:
        s = summarise_on(run, set(finished(run)))
        cells = [_stat(s["by_role"][r]["tokens_in"]) if r in s["by_role"] else NA for r in ROLES]
        ans_out = _stat(s["by_role"]["answer"]["tokens_out"]) if "answer" in s["by_role"] else NA
        out.append(f"| {run.label} | {' | '.join(cells)} | {ans_out} |")
    return out


def quality_table(runs: Sequence[Run]) -> list[str]:
    out = [
        "| Configuration | Items | Concept acc@1 | acc@3 | Prerequisite hit rate | "
        "Off-topic declined | Off-topic override (all / on off-topic items) | Shortlist recall | "
        "Classifier skipped |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for run in runs:
        q = summarise_on(run, set(finished(run)))["quality"]
        out.append(
            f"| {run.label} | {q['concept_accuracy@1']['n']} | "
            f"{_pct(q['concept_accuracy@1']['rate'])} | {_pct(q['concept_accuracy@3']['rate'])} | "
            f"{_pct(q['prerequisite_hit_rate']['rate'])} | "
            f"{_pct(q['off_topic_decline']['rate'])} (n={q['off_topic_decline']['n']}) | "
            f"{q['on_topic_override']} / {q['on_topic_override_on_off_topic_items']} | "
            f"{_pct(q['shortlist_recall']['rate'])} | {q['classifier_skipped']} |"
        )
    return out


def decision_table(rows: Sequence[tuple[str, Run, Run, dict[str, Any]]]) -> list[str]:
    out = [
        "| Optimisation | Compared with | Items | Δ acc@1 (pp) | Δ PHR (pp) | "
        "Δ classifier in | Δ controller in | Δ answer in | Δ input / turn | Decision |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for label, run, base, cmp in rows:
        checks = cmp["acceptance"]["checks"]
        ch = cmp["token_change"]

        def pct(role: str, ch: Mapping[str, Any] = ch) -> str:
            v = ch[role]["change_pct"]
            return NA if v is None else f"{v:+.1f}%"

        def pp(name: str, checks: Mapping[str, Any] = checks) -> str:
            v = checks[name]["delta_pp"]
            return NA if v is None else f"{v:+.1f}"

        decision = "**accepted**" if cmp["acceptance"]["accepted"] else "rejected"
        out.append(
            f"| {label} ({run.label}) | {base.label} | {cmp['items_compared']} | "
            f"{pp('concept_accuracy@1')} | {pp('prerequisite_hit_rate')} | {pct('classifier')} | "
            f"{pct('controller')} | {pct('answer')} | {pct('total')} | {decision} |"
        )
    return out


def offline_table(rows: Sequence[tuple[str, str, Mapping[str, Any]]]) -> list[str]:
    """Offline flag evaluations (scripts/offline_eval.py): (label, run id, its summary.json).

    Quality is decided offline only where the flag leaves the classifier prompt unchanged;
    otherwise the row says so and the decision comes from real classifier calls."""
    out = [
        "| Optimisation | Items | Concept acc@1 (baseline → flag) | PHR (baseline → flag) | "
        "Estimated prompt tokens / turn (baseline → flag) | Classifier skipped | "
        "Shortlist recall | Decision | Raw files |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for label, run_id, s in rows:
        b, c = s["baseline"], s["candidate"]
        if s.get("quality_decided_offline"):
            decision = "**accepted**" if s["acceptance"]["accepted"] else "rejected"
        else:
            decision = "not decided offline (classifier prompt changes)"
        out.append(
            f"| {label} | {c['items']} | {_pct(b['concept_accuracy@1'])} → "
            f"{_pct(c['concept_accuracy@1'])} | {_pct(b['prerequisite_hit_rate'])} → "
            f"{_pct(c['prerequisite_hit_rate'])} | {_f(b['prompt_tokens_est_total_mean'])} → "
            f"{_f(c['prompt_tokens_est_total_mean'])} | {c['classifier_skipped']} | "
            f"{_pct(c['shortlist_recall'])} | {decision} | "
            f"[items](../{run_id}/raw/items.jsonl) · [summary](../{run_id}/summary.json) · "
            f"[manifest](../{run_id}/manifest.json) |"
        )
    return out


def manifest_line(run: Run) -> str:
    m = run.manifest
    models = m.get("models", {})
    flags = ", ".join(m.get("flags_on") or []) or "none"
    # A run stopped by hand has no status and no counts in its manifest: count from raw/.
    status = m.get("status") or "stopped before the end (no status in the manifest)"
    done = m.get("items_finished", len(finished(run)))
    failed = m.get("items_failed", sum(1 for r in run.items if r.get("error")))
    return (
        f"- **{run.label}** `{run.run_id}`: status {status}, "
        f"{done}/{m.get('items_planned', '?')} finished, "
        f"{failed} failed; git {str(m.get('git_sha', ''))[:7]}; "
        f"generator {models.get('generator')}, embeddings {models.get('embeddings')}; "
        f"flags on: {flags}; retrieval only: {m.get('retrieval_only')}; "
        f"history turns: {m.get('history_turns')}"
    )
