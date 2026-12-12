"""Agreement between the test set's gold labels and an independent annotation (F3 step 5).

Each item has two set-valued labels: gold_concepts and gold_prerequisites. For Cohen's kappa
a set is turned into one categorical label (its sorted members joined with "+", or "none"),
so two raters agree on an item only when they chose exactly the same set. Mean Jaccard
overlap and "any overlap" are reported next to it, because exact-set agreement is strict for
multi-concept items.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

NONE = "none"


def label(values: Iterable[str]) -> str:
    """One categorical label for a set of concept ids."""
    items = sorted(set(values))
    return "+".join(items) if items else NONE


def cohen_kappa(a: Sequence[str], b: Sequence[str]) -> float | None:
    """Cohen's kappa for two raters' categorical labels; None when it is undefined (p_e = 1)."""
    if len(a) != len(b):
        raise ValueError("both raters must label the same items")
    n = len(a)
    if n == 0:
        return None
    p_o = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    p_e = sum(ca[k] * cb[k] for k in ca.keys() | cb.keys()) / (n * n)
    if p_e == 1:
        return None
    return (p_o - p_e) / (1 - p_e)


def jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    return len(sa & sb) / len(sa | sb)


def _field_stats(pairs: list[tuple[list[str], list[str]]]) -> dict[str, Any]:
    la = [label(x) for x, _ in pairs]
    lb = [label(y) for _, y in pairs]
    n = len(pairs)
    return {
        "n": n,
        "exact_agreement": (sum(x == y for x, y in zip(la, lb, strict=True)) / n) if n else None,
        "any_overlap": (
            sum(bool(set(x) & set(y)) or (not x and not y) for x, y in pairs) / n if n else None
        ),
        "mean_jaccard": (sum(jaccard(x, y) for x, y in pairs) / n) if n else None,
        "kappa": cohen_kappa(la, lb),
    }


def compare(
    original: Sequence[Mapping[str, Any]],
    annotated: Sequence[Mapping[str, Any]],
    subset_category: str = "unnamed_prerequisite",
) -> dict[str, Any]:
    """Overall and subset agreement for gold_concepts and gold_prerequisites, plus per-item rows."""
    by_id = {str(r["id"]): r for r in annotated}
    missing = [str(r["id"]) for r in original if str(r["id"]) not in by_id]
    extra = sorted(set(by_id) - {str(r["id"]) for r in original})
    if missing or extra:
        raise ValueError(f"annotation does not cover the test set: missing={missing} extra={extra}")

    rows: list[dict[str, Any]] = []
    for r in original:
        a = by_id[str(r["id"])]
        rows.append(
            {
                "id": r["id"],
                "category": r.get("category"),
                "original_concepts": sorted(r.get("gold_concepts") or []),
                "annotator_concepts": sorted(a.get("gold_concepts") or []),
                "original_prerequisites": sorted(r.get("gold_prerequisites") or []),
                "annotator_prerequisites": sorted(a.get("gold_prerequisites") or []),
                "annotator_reason": a.get("reason", ""),
            }
        )
    for row in rows:
        row["concepts_agree"] = row["original_concepts"] == row["annotator_concepts"]
        row["prerequisites_agree"] = row["original_prerequisites"] == row["annotator_prerequisites"]

    def stats(selected: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "concepts": _field_stats(
                [(x["original_concepts"], x["annotator_concepts"]) for x in selected]
            ),
            "prerequisites": _field_stats(
                [(x["original_prerequisites"], x["annotator_prerequisites"]) for x in selected]
            ),
        }

    subset = [x for x in rows if x["category"] == subset_category]
    by_category: dict[str, Any] = {}
    for cat in sorted({str(x["category"]) for x in rows}):
        by_category[cat] = stats([x for x in rows if x["category"] == cat])
    return {
        "overall": stats(rows),
        "subset": {"category": subset_category, **stats(subset)},
        "by_category": by_category,
        "items": rows,
        "disagreements": [
            x for x in rows if not (x["concepts_agree"] and x["prerequisites_agree"])
        ],
    }


def apply_adjudication(
    original: Sequence[Mapping[str, Any]], decisions: Sequence[Mapping[str, Any]]
) -> tuple[list[dict[str, Any]], list[str]]:
    """Return the test set with every decision == "update" applied, and the changed ids.

    A decision is {id, decision: keep|update, reason, gold_concepts?, gold_prerequisites?}.
    Every decision needs a written reason; "update" must give the new label(s).
    """
    by_id = {str(d["id"]): d for d in decisions}
    known = {str(r["id"]) for r in original}
    unknown = sorted(set(by_id) - known)
    if unknown:
        raise ValueError(f"adjudication names unknown items: {unknown}")
    out: list[dict[str, Any]] = []
    changed: list[str] = []
    for r in original:
        row = dict(r)
        d = by_id.get(str(r["id"]))
        if d is not None:
            if d.get("decision") not in {"keep", "update"}:
                raise ValueError(f"{r['id']}: decision must be keep or update")
            if not str(d.get("reason", "")).strip():
                raise ValueError(f"{r['id']}: every adjudication needs a written reason")
            if d["decision"] == "update":
                if "gold_concepts" not in d and "gold_prerequisites" not in d:
                    raise ValueError(f"{r['id']}: an update must give new labels")
                for field in ("gold_concepts", "gold_prerequisites"):
                    if field in d:
                        row[field] = list(d[field])
                if row != dict(r):
                    changed.append(str(r["id"]))
        out.append(row)
    return out, changed
