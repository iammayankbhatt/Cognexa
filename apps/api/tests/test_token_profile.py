"""F2 token profiling: split, stratified sampling, statistics, acceptance rule, throttle, and an
end-to-end pipeline check of scripts/token_profile.py on the offline graph with the fake model
(a pipeline check only: fake numbers never go in a results table)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evaluation import token_stats as ts  # noqa: E402

SCRIPT = REPO / "scripts" / "token_profile.py"


def load_script() -> Any:
    spec = importlib.util.spec_from_file_location("token_profile", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def items(counts: dict[str, int]) -> list[dict[str, Any]]:
    out = []
    for cat, n in counts.items():
        out += [{"id": f"{cat}-{i:02d}", "category": cat} for i in range(n)]
    return out


# ---------------------------------------------------------------- sampling


def test_allocation_is_proportional_with_largest_remainder() -> None:
    # 85-item test set, 30 items: quotas 9.53, 7.76, 5.29, 4.59, 2.82; floors sum to 27, the
    # 3 left go to the largest remainders: off (.82), direct (.76), misc (.59)
    counts = {"unnamed": 27, "direct": 22, "multi": 15, "misc": 13, "off": 8}
    assert ts.allocate(counts, 30) == {"unnamed": 9, "direct": 8, "multi": 5, "misc": 5, "off": 3}
    assert ts.allocate(counts, 100) == counts


def test_split_is_seeded_disjoint_and_stratified() -> None:
    data = items({"a": 27, "b": 22, "c": 15, "d": 13, "e": 8})
    s1, s2 = ts.make_split(data, 25, 30, 7), ts.make_split(data, 25, 30, 7)
    assert s1 == s2  # same seed, same split
    assert not set(s1["dev"]) & set(s1["report"])
    assert set(s1["sample"]) <= set(s1["report"])
    assert len(s1["dev"]) == 25 and len(s1["report"]) == 60 and len(s1["sample"]) == 30
    cats = {i["id"]: i["category"] for i in data}
    assert {cats[i] for i in s1["dev"]} == {"a", "b", "c", "d", "e"}


def test_committed_split_matches_the_test_set() -> None:
    split = json.loads((REPO / "evaluation" / "configs" / "f2_split.json").read_text("utf-8"))
    testset = [
        json.loads(x)
        for x in (REPO / "data/subjects/dsa/eval/testset.jsonl").read_text("utf-8").splitlines()
        if x.strip()
    ]
    ids = {i["id"] for i in testset}
    assert set(split["dev"]) | set(split["report"]) == ids
    assert not set(split["dev"]) & set(split["report"])
    assert set(split["sample"]) <= set(split["report"]) and len(split["sample"]) == 30


# ---------------------------------------------------------------- statistics


def test_p95_median_mean_by_hand() -> None:
    vals = [float(v) for v in range(1, 21)]  # 1..20
    d = ts.describe(vals)
    assert d == {"n": 20, "mean": 10.5, "median": 10.5, "p95": 19.0}  # ceil(19) = 19th value
    assert ts.describe([]) == {"n": 0, "mean": None, "median": None, "p95": None}
    assert ts.p95([5.0]) == 5.0 and ts.median([3.0, 1.0, 2.0]) == 2.0


def run_records() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    finals = [
        {"item_id": "i1", "attempt": 1, "category": "direct", "gold_concepts": ["a"],
         "gold_prerequisites": [], "matched": ["a"], "contexts": [{"concept_id": "a"}],
         "latency_ms": 100, "answered": True, "shortlist": ["a", "b"]},
        {"item_id": "i2", "attempt": 2, "category": "unnamed_prerequisite", "gold_concepts": ["b"],
         "gold_prerequisites": ["c"], "matched": ["x"], "contexts": [{"concept_id": "c"}],
         "latency_ms": 300, "answered": True, "shortlist": ["x"]},
        {"item_id": "i3", "attempt": 1, "category": "direct", "error": "boom"},
    ]  # fmt: skip
    calls = [
        {"item_id": "i1", "attempt": 1, "role": "classifier", "tokens_in": 100, "tokens_out": 10,
         "usage_reported": True},
        {"item_id": "i1", "attempt": 1, "role": "answer", "tokens_in": 300, "tokens_out": 90,
         "usage_reported": True},
        # a failed first attempt of i2: paid for, but not part of the reported item
        {"item_id": "i2", "attempt": 1, "role": "classifier", "tokens_in": 999, "tokens_out": 9},
        {"item_id": "i2", "attempt": 2, "role": "classifier", "tokens_in": 200, "tokens_out": 20,
         "usage_reported": True},
    ]  # fmt: skip
    return finals, calls


def test_summary_counts_only_the_final_attempt_of_finished_items() -> None:
    finals, calls = run_records()
    s = ts.summarise_run(finals, calls)
    assert (s["items"], s["failed"], s["calls"], s["calls_with_reported_usage"]) == (3, 1, 3, 3)
    assert s["tokens_in"]["mean"] == 300.0  # i1: 400, i2: 200
    assert s["tokens_out"]["mean"] == 60.0  # i1: 100, i2: 20
    assert s["by_role"]["answer"]["tokens_in"]["mean"] == 150.0  # 300 and 0
    q = s["quality"]
    assert q["concept_accuracy@1"] == {"n": 2, "rate": 0.5}
    assert q["prerequisite_hit_rate"] == {"n": 1, "rate": 1.0}
    assert q["shortlist_recall"] == {"n": 2, "rate": 0.5}  # i2's gold "b" not shortlisted


def test_acceptance_rule_uses_the_two_point_tolerance() -> None:
    def summary(acc: float, phr: float) -> dict[str, Any]:
        return {"quality": {"concept_accuracy@1": {"rate": acc},
                            "prerequisite_hit_rate": {"rate": phr}}}  # fmt: skip

    base = summary(0.80, 0.70)
    assert ts.accept(base, summary(0.79, 0.70))["accepted"]  # -1 point
    assert ts.accept(base, summary(0.78, 0.71))["accepted"]  # exactly -2 points
    verdict = ts.accept(base, summary(0.7666, 0.80))  # -3.3 points on accuracy
    assert not verdict["accepted"]
    assert verdict["checks"]["concept_accuracy@1"]["delta_pp"] == -3.34


# ---------------------------------------------------------------- throttle


def test_throttle_waits_until_the_window_has_room() -> None:
    mod = load_script()
    now = [0.0]
    t = mod.Throttle(tpm=8000, rpm=30, clock=lambda: now[0])
    assert t.delay() == 0.0
    t.add(5000, 3)
    now[0] = 10.0
    assert t.delay() == pytest.approx(50.5)  # 5000 + an expected 5000 > 8000
    now[0] = 61.0
    assert t.delay() == 0.0  # the first turn left the window
    unlimited = mod.Throttle(0, 0)
    unlimited.add(10**6, 100)
    assert unlimited.delay() == 0.0


def test_options_parser_baseline_and_overrides() -> None:
    mod = load_script()
    from app.tutor.options import TutorOptions

    opts = mod.parse_opts(TutorOptions(), ["token_estimator=calibrated"], baseline=True)
    assert opts.token_estimator == "calibrated"
    assert all(not getattr(opts, n) for n in TutorOptions.flag_names())
    with pytest.raises(SystemExit):
        mod.parse_opts(TutorOptions(), ["no_such_option=1"], baseline=False)


# ---------------------------------------------------------------- end to end (pipeline check)


async def test_token_profile_runs_offline_and_resumes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = load_script()
    monkeypatch.setattr(mod, "REPORTS", tmp_path)
    monkeypatch.setattr(mod, "REPLAY", tmp_path / "replay")
    for key in ("LLM_PRIMARY_PROVIDER", "LLM_FALLBACK_PROVIDER", "EMBEDDING_PROVIDER"):
        monkeypatch.setenv(key, "fake")
    monkeypatch.setenv("LLM_PRIMARY_MODEL", "fake-model")
    monkeypatch.setenv("EMBEDDING_MODEL", "fake-embedding")
    split = json.loads(mod.SPLIT.read_text("utf-8"))
    ids = split["sample"][:3]
    args = mod.build_parser().parse_args(
        ["--run-id", "t1", "--offline", "--baseline", "--ids", *ids]
    )
    assert await mod.run(args) == 0
    run = tmp_path / "t1"
    manifest = json.loads((run / "manifest.json").read_text("utf-8"))
    assert manifest["pipeline_check_only"] is True and manifest["status"] == "complete"
    assert manifest["items_finished"] == 3 and manifest["flags_on"] == []
    assert manifest["models"]["generator"] == "fake:fake-model"
    items = [json.loads(x) for x in (run / "raw" / "items.jsonl").read_text("utf-8").splitlines()]
    calls = [json.loads(x) for x in (run / "raw" / "calls.jsonl").read_text("utf-8").splitlines()]
    assert [i["item_id"] for i in items] == ids
    assert {c["role"] for c in calls} <= {"classifier", "controller", "answer"}
    assert all("contexts" in i and "trace" in i for i in items)
    summary = json.loads((run / "summary.json").read_text("utf-8"))
    assert summary["items"] == 3 and summary["calls"] == len(calls)

    # refuses to overwrite; --resume with nothing left to do changes nothing
    assert await mod.run(args) == 1
    resume = mod.build_parser().parse_args(["--run-id", "t1", "--resume"])
    assert await mod.run(resume) == 0
    assert len((run / "raw" / "items.jsonl").read_text("utf-8").splitlines()) == 3


def offline_env(mod: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    monkeypatch.setattr(mod, "REPORTS", tmp_path)
    monkeypatch.setattr(mod, "REPLAY", tmp_path / "replay")
    for key in ("LLM_PRIMARY_PROVIDER", "LLM_FALLBACK_PROVIDER", "EMBEDDING_PROVIDER"):
        monkeypatch.setenv(key, "fake")
    monkeypatch.setenv("LLM_PRIMARY_MODEL", "fake-model")
    monkeypatch.setenv("EMBEDDING_MODEL", "fake-embedding")
    split = json.loads(mod.SPLIT.read_text("utf-8"))
    return list(split["sample"][:3])


def read(run: Path, name: str) -> list[dict[str, Any]]:
    return [json.loads(x) for x in (run / "raw" / name).read_text("utf-8").splitlines()]


async def test_identical_rerun_is_replayed_and_every_reuse_is_logged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = load_script()
    ids = offline_env(mod, tmp_path, monkeypatch)
    common = ["--offline", "--baseline", "--ids", *ids]
    assert await mod.run(mod.build_parser().parse_args(["--run-id", "r1", *common])) == 0
    assert await mod.run(mod.build_parser().parse_args(["--run-id", "r2", *common])) == 0
    m1 = json.loads((tmp_path / "r1" / "manifest.json").read_text("utf-8"))
    m2 = json.loads((tmp_path / "r2" / "manifest.json").read_text("utf-8"))
    assert m1["replay"]["calls_replayed"] == 0 and m1["replay"]["calls_real"] > 0
    assert m2["replay"]["calls_real"] == 0
    assert m2["replay"]["calls_replayed"] == m1["replay"]["calls_real"]
    assert len(m2["replay"]["reuses"]) == m2["replay"]["calls_replayed"]
    assert {r["source_run"] for r in m2["replay"]["reuses"]} == {"r1"}
    assert m2["replay"]["tokens_replayed"] == m1["replay"]["tokens_real"]
    assert m2["learner"]["quick_check_reply"] == "I'm not sure."
    calls = read(tmp_path / "r2", "calls.jsonl")
    assert all(c["replayed"] and c["replay_source"]["source_run"] == "r1" for c in calls)
    s2 = json.loads((tmp_path / "r2" / "summary.json").read_text("utf-8"))
    s1 = json.loads((tmp_path / "r1" / "summary.json").read_text("utf-8"))
    assert s2["tokens_in"] == s1["tokens_in"]  # what the configuration uses
    assert s2["tokens_real"]["mean"] == 0  # what was spent now


async def test_replay_only_spends_nothing_and_fails_items_whose_prompt_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = load_script()
    ids = offline_env(mod, tmp_path, monkeypatch)
    common = ["--offline", "--baseline", "--ids", *ids]
    assert await mod.run(mod.build_parser().parse_args(["--run-id", "r1", *common])) == 0
    trimmed = ["--run-id", "r3", *common, "--replay-only", "--opt", "opt_prompt_trim=true"]
    assert await mod.run(mod.build_parser().parse_args(trimmed)) == 3
    m3 = json.loads((tmp_path / "r3" / "manifest.json").read_text("utf-8"))
    assert m3["replay"]["calls_real"] == 0 and m3["status"].startswith("partial")
    items = read(tmp_path / "r3", "items.jsonl")
    # the classifier and the answer prompt both changed: whichever fails first names it
    assert items and all("replay-only" in i["error"] for i in items)
    assert len(items) == len(ids)  # replay-only does not retry


async def test_classifier_only_calls_only_the_classifier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = load_script()
    ids = offline_env(mod, tmp_path, monkeypatch)
    args = ["--run-id", "c1", "--offline", "--baseline", "--classifier-only", "--ids", *ids]
    assert await mod.run(mod.build_parser().parse_args(args)) == 0
    calls = read(tmp_path / "c1", "calls.jsonl")
    assert calls and {c["role"] for c in calls} == {"classifier"}
    m = json.loads((tmp_path / "c1" / "manifest.json").read_text("utf-8"))
    assert m["classifier_only"] is True and m["agentic"] is False
    assert all("contexts" in i for i in read(tmp_path / "c1", "items.jsonl"))


def test_baseline_resets_the_reasoning_effort_flag() -> None:
    from app.tutor.options import TutorOptions

    mod = load_script()
    opts = mod.parse_opts(TutorOptions(opt_reasoning_effort="low"), [], baseline=True)
    assert opts.opt_reasoning_effort == "" and opts.reasoning_effort is None
    low = mod.parse_opts(TutorOptions(), ["opt_reasoning_effort=low"], baseline=True)
    assert low.reasoning_effort == "low"


@pytest.mark.parametrize(
    ("message", "seconds"),
    [
        (
            "Rate limit reached ... (TPD) ... Please try again in 15m44.352s. Need more",
            944.352 + 60,
        ),
        # a whole turn must fit: (197193 + 13000 - 200000) / (200000 / 86400) s > the named 6.5 min
        (
            "(TPD): Limit 200000, Used 197193, Requested 3718. Please try again in 6m33.552s.",
            (197193 + 13000 - 200000) / (200000 / 86400) + 60,
        ),
        ("Please try again in 1h2m3s.", 3723 + 60),
        ("Please try again in 21.8625s.", 21.8625 + 60),
        ("Please try again in 9h0m0s.", None),  # longer than the 8-hour cap: stop instead
        ("daily limit reached", None),  # no time named: stop instead
    ],
)
def test_daily_wait_reads_the_providers_retry_time(message: str, seconds: float | None) -> None:
    wait = load_script().daily_wait_s(message)
    assert wait == (pytest.approx(seconds) if seconds is not None else None)
