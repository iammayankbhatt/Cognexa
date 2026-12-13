"""evaluation/study_stats.py on a clearly labelled SYNTHETIC export (never real participants).

The fixture `fixtures/study_export_SYNTHETIC.csv` is random numbers made up to exercise the
analysis code. Nothing computed from it is a result.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("scipy")
pd = pytest.importorskip("pandas")

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from evaluation import study_stats as ss  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "study_export_SYNTHETIC.csv"


def test_refuses_rows_marked_synthetic_unless_allowed() -> None:
    df = pd.read_csv(FIXTURE)
    with pytest.raises(SystemExit):
        ss.analyse(df)
    res = ss.analyse(df, allow_synthetic=True)
    assert res["synthetic"] is True
    assert "SYNTHETIC" in ss.to_markdown(res)


def test_exclusions_follow_the_plan_in_order() -> None:
    res = ss.analyse(pd.read_csv(FIXTURE), allow_synthetic=True)
    ex = res["exclusions"]
    assert ex["enrolled"] == {"adaptive": 70, "baseline": 70}
    assert sum(ex["E1_missing_pre_or_post"].values()) == 5
    assert sum(ex["E3_pretest_at_ceiling_gain_undefined"].values()) == 1
    assert sum(res["n"].values()) == 140 - 5 - 1
    assert res["status"] == "confirmatory"  # both groups still have >= 64


def test_primary_numbers_are_self_consistent() -> None:
    res = ss.analyse(pd.read_csv(FIXTURE), allow_synthetic=True)
    p = res["primary"]
    lo, hi = p["difference_ci95"]
    assert lo < p["difference"] < hi
    assert p["welch_p"] < 0.05  # the synthetic groups were generated with a real gap
    assert p["cohen_d_ci95"][0] < p["cohen_d"] < p["cohen_d_ci95"][1]
    assert -1 <= p["rank_biserial"] <= 1
    assert res["power"]["minimum_detectable_d_at_80pct_power"] is not None


def test_power_matches_the_planned_sample_size() -> None:
    assert ss.power_two_sample(0.5, 64, 64) >= 0.8 > ss.power_two_sample(0.5, 63, 63)


def test_small_sample_is_labelled_pilot_and_tiny_groups_run_no_tests() -> None:
    df = pd.read_csv(FIXTURE)
    small = pd.concat([df[df.group == "adaptive"].head(20), df[df.group == "baseline"].head(20)])
    assert ss.analyse(small, allow_synthetic=True)["status"] == "pilot / underpowered"
    tiny = pd.concat([df[df.group == "adaptive"].head(1), df[df.group == "baseline"].head(1)])
    assert ss.analyse(tiny, allow_synthetic=True)["primary"] is None


def test_duplicate_participants_are_refused() -> None:
    df = pd.read_csv(FIXTURE)
    with pytest.raises(SystemExit):
        ss.analyse(pd.concat([df, df.head(1)]), allow_synthetic=True)
