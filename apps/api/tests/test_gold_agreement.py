"""Unit tests for evaluation/gold_agreement.py. All fixtures here are synthetic."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from evaluation import gold_agreement as ga  # noqa: E402


def test_label_is_order_free_and_names_empty_sets() -> None:
    assert ga.label(["b", "a"]) == ga.label(["a", "b"]) == "a+b"
    assert ga.label([]) == "none"


def test_kappa_perfect_chance_and_undefined() -> None:
    assert ga.cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == pytest.approx(1.0)
    # p_o = 0.5, p_e = 0.5 -> kappa 0
    assert ga.cohen_kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == pytest.approx(0.0)
    assert ga.cohen_kappa(["a", "a"], ["a", "a"]) is None
    assert ga.cohen_kappa([], []) is None
    with pytest.raises(ValueError):
        ga.cohen_kappa(["a"], [])


def test_kappa_matches_hand_computation() -> None:
    a = ["x", "x", "y", "y", "y", "z"]
    b = ["x", "y", "y", "y", "z", "z"]
    p_o = 4 / 6
    p_e = (2 * 1 + 3 * 3 + 1 * 2) / 36
    assert ga.cohen_kappa(a, b) == pytest.approx((p_o - p_e) / (1 - p_e))


def test_jaccard() -> None:
    assert ga.jaccard([], []) == 1.0
    assert ga.jaccard(["a"], []) == 0.0
    assert ga.jaccard(["a", "b"], ["b", "c"]) == pytest.approx(1 / 3)


SYNTH_ORIGINAL = [
    {"id": "s1", "category": "direct", "gold_concepts": ["a"], "gold_prerequisites": []},
    {
        "id": "s2",
        "category": "unnamed_prerequisite",
        "gold_concepts": ["b"],
        "gold_prerequisites": ["a"],
    },
    {
        "id": "s3",
        "category": "unnamed_prerequisite",
        "gold_concepts": ["c"],
        "gold_prerequisites": ["b"],
    },
    {"id": "s4", "category": "off_topic", "gold_concepts": [], "gold_prerequisites": []},
]


def test_compare_overall_subset_and_disagreements() -> None:
    annotated = [
        {"id": "s1", "gold_concepts": ["a"], "gold_prerequisites": []},
        {"id": "s2", "gold_concepts": ["b"], "gold_prerequisites": ["a"]},
        {"id": "s3", "gold_concepts": ["c", "d"], "gold_prerequisites": []},
        {"id": "s4", "gold_concepts": [], "gold_prerequisites": [], "reason": "off"},
    ]
    r = ga.compare(SYNTH_ORIGINAL, annotated)
    assert r["overall"]["concepts"]["exact_agreement"] == pytest.approx(0.75)
    assert r["overall"]["concepts"]["any_overlap"] == pytest.approx(1.0)
    assert r["overall"]["prerequisites"]["exact_agreement"] == pytest.approx(0.75)
    assert r["subset"]["category"] == "unnamed_prerequisite"
    assert r["subset"]["prerequisites"]["n"] == 2
    assert [d["id"] for d in r["disagreements"]] == ["s3"]
    assert set(r["by_category"]) == {"direct", "off_topic", "unnamed_prerequisite"}


def test_compare_requires_full_coverage() -> None:
    with pytest.raises(ValueError, match="missing"):
        ga.compare(SYNTH_ORIGINAL, SYNTH_ORIGINAL[:3])


def test_apply_adjudication_updates_only_supported_items() -> None:
    decisions = [
        {"id": "s2", "decision": "keep", "reason": "original label holds"},
        {
            "id": "s3",
            "decision": "update",
            "reason": "d is also needed",
            "gold_concepts": ["c", "d"],
        },
    ]
    out, changed = ga.apply_adjudication(SYNTH_ORIGINAL, decisions)
    assert changed == ["s3"]
    assert out[2]["gold_concepts"] == ["c", "d"]
    assert out[2]["gold_prerequisites"] == ["b"]
    assert out[1] == SYNTH_ORIGINAL[1]
    assert SYNTH_ORIGINAL[2]["gold_concepts"] == ["c"]  # input untouched


@pytest.mark.parametrize(
    "decision",
    [
        {"id": "s1", "decision": "keep", "reason": "  "},
        {"id": "s1", "decision": "maybe", "reason": "x"},
        {"id": "s1", "decision": "update", "reason": "x"},
        {"id": "zz", "decision": "keep", "reason": "x"},
    ],
)
def test_apply_adjudication_rejects_bad_decisions(decision: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        ga.apply_adjudication(SYNTH_ORIGINAL, [decision])
