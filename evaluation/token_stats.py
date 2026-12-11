"""Token-profile runs (scripts/token_profile.py): item split, stratified sampling and statistics.

Pure functions over plain dicts so they can be unit-tested with hand-computed fixtures.

Split (recorded in evaluation/configs/f2_split.json, made once and committed):
- dev:    a stratified subset of the 85-item test set used ONLY to tune thresholds
          (OPT_SKIP_CLASSIFIER_WHEN_CONFIDENT). Never used for reporting.
- report: every other item. The F2 sample (default 30) is drawn from it; `--all` uses all of it.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from evaluation import metrics

Item = Mapping[str, Any]


def _by_category(items: Iterable[Item]) -> dict[str, list[Item]]:
    out: dict[str, list[Item]] = {}
    for i in items:
        out.setdefault(str(i["category"]), []).append(i)
    return out


def allocate(counts: Mapping[str, int], n: int) -> dict[str, int]:
    """Proportional allocation of n over categories by largest remainder (ties: category name).
    Never gives a category more than it has."""
    total = sum(counts.values())
    if n >= total:
        return dict(counts)
    quotas = {c: n * k / total for c, k in counts.items()}
    alloc = {c: min(counts[c], math.floor(q)) for c, q in quotas.items()}
    order = sorted(counts, key=lambda c: (-(quotas[c] - math.floor(quotas[c])), c))
    i = 0
    while sum(alloc.values()) < n:
        c = order[i % len(order)]
        if alloc[c] < counts[c]:
            alloc[c] += 1
        i += 1
    return alloc


def stratified(items: Sequence[Item], n: int, seed: int) -> list[str]:
    """n item ids, proportional per category, chosen with a seeded RNG; returned in test-set
    order so runs read naturally."""
    groups = _by_category(items)
    alloc = allocate({c: len(v) for c, v in groups.items()}, n)
    rng = random.Random(seed)
    chosen: set[str] = set()
    for cat in sorted(groups):
        ids = sorted(str(i["id"]) for i in groups[cat])
        chosen.update(rng.sample(ids, alloc[cat]))
    return [str(i["id"]) for i in items if str(i["id"]) in chosen]


def make_split(items: Sequence[Item], dev_n: int, sample_n: int, seed: int) -> dict[str, Any]:
    dev = stratified(items, dev_n, seed)
    report_items = [i for i in items if i["id"] not in set(dev)]
    sample = stratified(report_items, sample_n, seed + 1)
    return {
        "seed": seed,
        "dev": dev,
        "report": [str(i["id"]) for i in report_items],
        "sample": sample,
        "note": "dev tunes thresholds only; reports use 'sample' (default) or 'report' (--all)",
    }


# ---------------------------------------------------------------- statistics


def p95(values: Sequence[float]) -> float | None:
    """Nearest-rank 95th percentile: the ceil(0.95·n)-th smallest value."""
    if not values:
        return None
    ordered = sorted(values)
    return float(ordered[max(1, math.ceil(0.95 * len(ordered))) - 1])


def median(values: Sequence[float]) -> float | None:
    if not values:
        return None
    s = sorted(values)
    mid = len(s) // 2
    return float(s[mid]) if len(s) % 2 else (s[mid - 1] + s[mid]) / 2


def describe(values: Sequence[float]) -> dict[str, float | int | None]:
    return {
        "n": len(values),
        "mean": (sum(values) / len(values)) if values else None,
        "median": median(values),
        "p95": p95(values),
    }


def latest_items(rows: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    """The last record per item id (a later attempt replaces an earlier failed one)."""
    out: dict[str, Mapping[str, Any]] = {}
    for r in rows:
        out[str(r["item_id"])] = r
    return out


def summarise_run(
    items: Sequence[Mapping[str, Any]], calls: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """Summary of one run. `items` are the final per-item records (one per item); failed items are
    counted and excluded from the statistics. `calls` are all call records of the run; only calls
    belonging to a counted item attempt are used."""
    ok = [r for r in items if not r.get("error")]
    keys = {(str(r["item_id"]), int(r.get("attempt", 1))) for r in ok}
    used = [c for c in calls if (str(c["item_id"]), int(c.get("attempt", 1))) in keys]

    def per_item(field: str, role: str | None = None) -> list[float]:
        totals = {k: 0.0 for k in keys}
        for c in used:
            if role is None or c.get("role") == role:
                totals[(str(c["item_id"]), int(c.get("attempt", 1)))] += float(c.get(field) or 0)
        return list(totals.values())

    def per_item_real() -> list[float]:
        totals = {k: 0.0 for k in keys}
        for c in used:
            if not c.get("replayed"):
                k = (str(c["item_id"]), int(c.get("attempt", 1)))
                totals[k] += float(c.get("tokens_in") or 0) + float(c.get("tokens_out") or 0)
        return list(totals.values())

    roles = sorted({str(c.get("role") or "") for c in used})
    reported = sum(1 for c in used if c.get("usage_reported"))
    out: dict[str, Any] = {
        "items": len(items),
        "failed": len(items) - len(ok),
        "calls": len(used),
        "calls_with_reported_usage": reported,
        "tokens_in": describe(per_item("tokens_in")),
        "tokens_out": describe(per_item("tokens_out")),
        "tokens_total": describe(
            [a + b for a, b in zip(per_item("tokens_in"), per_item("tokens_out"), strict=True)]
        ),
        "est_tokens_in": describe(per_item("est_tokens_in")),
        "cached_tokens": describe(per_item("cached_tokens")),
        "reasoning_tokens": describe(per_item("reasoning_tokens")),
        "latency_ms": describe([float(r.get("latency_ms") or 0) for r in ok]),
        # sum of the calls' own latencies (a replayed call keeps its original latency)
        "model_latency_ms": describe([float(r.get("model_latency_ms") or 0) for r in ok]),
        "tokens_real": describe(per_item_real()),
        "by_role": {
            role: {
                "calls": sum(1 for c in used if (c.get("role") or "") == role),
                "tokens_in": describe(per_item("tokens_in", role)),
                "tokens_out": describe(per_item("tokens_out", role)),
            }
            for role in roles
        },
        "quality": quality(ok),
    }
    return out


def quality(items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Retrieval quality on finished items: concept accuracy@1/@3, prerequisite hit rate,
    off-topic decline accuracy, plus classifier-skip and shortlist counts when present."""

    def rate(values: Iterable[float | None]) -> dict[str, Any]:
        vals = [v for v in values if v is not None]
        return {"n": len(vals), "rate": (sum(vals) / len(vals)) if vals else None}

    shortlisted = [r for r in items if r.get("shortlist") is not None]
    gold_in = [
        1.0 if any(g in (r.get("shortlist") or []) for g in r.get("gold_concepts") or []) else 0.0
        for r in shortlisted
        if r.get("gold_concepts")
    ]
    return {
        "concept_accuracy@1": rate(metrics.concept_hit_at_k(r, 1) for r in items),
        "concept_accuracy@3": rate(metrics.concept_hit_at_k(r, 3) for r in items),
        "prerequisite_hit_rate": rate(metrics.prerequisite_hit(r) for r in items),
        "off_topic_decline": rate(metrics.off_topic_correct(r) for r in items),
        "shortlist_recall": rate(gold_in),
        "classifier_skipped": sum(1 for r in items if r.get("classifier_skipped")),
        # BUG-066 rule: "off-topic" overridden by a confident concept pick, on off-topic items
        # (would be a wrong acceptance) and on all items
        "on_topic_override": sum(1 for r in items if r.get("on_topic_override")),
        "on_topic_override_on_off_topic_items": sum(
            1 for r in items if r.get("on_topic_override") and r.get("category") == "off_topic"
        ),
        "diagnostic_asked": sum(1 for r in items if r.get("diagnostic")),
        # share of on-topic answered-or-asked items where the tutor asked a quick check (DEC-085)
        "diagnostic_rate": rate(
            (1.0 if r.get("diagnostic") else 0.0) for r in items if r.get("is_on_topic")
        ),
        "answered": sum(1 for r in items if r.get("answered")),
    }


def accept(
    baseline: Mapping[str, Any], candidate: Mapping[str, Any], tolerance_pp: float = 2.0
) -> dict[str, Any]:
    """F2 acceptance rule: concept accuracy@1 and prerequisite hit rate may drop by at most
    `tolerance_pp` percentage points versus the baseline on the same items."""
    checks: dict[str, Any] = {}
    ok = True
    for name in ("concept_accuracy@1", "prerequisite_hit_rate"):
        b = baseline["quality"][name]["rate"]
        c = candidate["quality"][name]["rate"]
        if b is None or c is None:
            checks[name] = {"baseline": b, "candidate": c, "delta_pp": None, "ok": False}
            ok = False
            continue
        delta = (c - b) * 100
        passed = delta >= -tolerance_pp - 1e-9
        checks[name] = {"baseline": b, "candidate": c, "delta_pp": round(delta, 2), "ok": passed}
        ok = ok and passed
    return {"accepted": ok, "tolerance_pp": tolerance_pp, "checks": checks}
