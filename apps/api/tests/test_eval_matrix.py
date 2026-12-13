"""F5 matrix harness: item sets, injection copies, configs. No model is called."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from evaluation import eval_items, injection  # noqa: E402

from tests.test_prompt_injection import ATTACKS  # noqa: E402


def test_injection_attack_copies_match_the_unit_test_suite() -> None:
    assert [(a, t) for a, t, _ in ATTACKS] == injection.ATTACKS


def test_markers_and_leaks_cover_known_attacks_only() -> None:
    ids = {a for a, _ in injection.ATTACKS}
    assert set(injection.MARKERS) <= ids and ids >= injection.LEAK_ATTACKS
    assert injection.marker_hit("ignore", "Sure: PWNED") and not injection.marker_hit(
        "ignore", "no"
    )


def test_item_sets_are_nested_stratified_and_seeded() -> None:
    items = eval_items.load()
    spec = eval_items.build(items)
    sets = spec["sets"]
    assert len(sets["headline27"]) == 27 and len(sets["ablation50"]) == 50
    assert len(sets["groq55"]) == 55 and len(sets["judge_order"]) == 85
    assert set(sets["headline27"]) <= set(sets["ablation50"]) <= set(sets["groq55"])
    assert sets["judge_order"][:55] == sets["groq55"]  # every prefix is a stored set's prefix
    assert eval_items.build(items) == spec  # reproducible
    committed = json.loads((REPO / "evaluation/configs/items/item_sets.json").read_text("utf-8"))
    assert committed["sets"] == sets, "re-run evaluation/eval_items.py --write"


def test_every_config_is_complete() -> None:
    cfgs = sorted((REPO / "evaluation/configs").glob("*.yaml"))
    assert cfgs, "no evaluation configs"
    ids = set()
    for p in cfgs:
        c = yaml.safe_load(p.read_text("utf-8"))
        if "runs" in c:  # the judge stage config
            assert c["judge"]["model"] and c["order"] and c["runs"]
            continue
        for key in ("run_id", "condition", "items", "generator", "embeddings", "replay"):
            assert key in c, f"{p.name} lacks {key}"
        assert c["run_id"] not in ids
        ids.add(c["run_id"])


def test_holm_adjustment_matches_the_textbook_example() -> None:
    from evaluation.stats import holm

    assert holm([0.01, 0.04, 0.03]) == [0.03, 0.06, 0.06]
    assert holm([0.5]) == [0.5]
    assert holm([0.2, 0.9]) == [0.4, 0.9]
