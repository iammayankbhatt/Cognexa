"""F2 report builder (evaluation/token_report.py, scripts/token_report.py) on hand-computed
synthetic fixtures. These fixtures test the arithmetic only; they are not results."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evaluation import token_report as tr  # noqa: E402


def item(item_id: str, matched: list[str], prereq_ok: bool, *, error: str | None = None,
         attempt: int = 1, category: str = "direct") -> dict[str, Any]:  # fmt: skip
    rec: dict[str, Any] = {
        "item_id": item_id,
        "category": category,
        "attempt": attempt,
        "gold_concepts": ["a"],
        "gold_prerequisites": ["p"],
    }
    if error:
        rec["error"] = error
        return rec
    rec.update(
        matched=matched,
        contexts=[{"concept_id": "p"}] if prereq_ok else [{"concept_id": "x"}],
        latency_ms=1000,
        answered=True,
    )
    return rec


def call(item_id: str, role: str, tin: int, tout: int, attempt: int = 1) -> dict[str, Any]:
    return {"item_id": item_id, "attempt": attempt, "role": role, "tokens_in": tin,
            "tokens_out": tout, "usage_reported": True}  # fmt: skip


def run(label: str, items: list[dict[str, Any]], calls: list[dict[str, Any]]) -> tr.Run:
    return tr.Run(label, f"run-{label}", {"status": "complete"}, items, calls)


BASE = run(
    "base",
    [
        item("1", ["a"], True),
        item("2", ["a"], True),
        item("3", ["b"], False),
        item("4", ["a"], True),
    ],
    [
        *[call(i, "classifier", 1000, 50) for i in "1234"],
        *[call(i, "answer", 3000, 500) for i in "1234"],
    ],
)


def test_compare_uses_items_both_runs_finished() -> None:
    # candidate: item 4 failed (its first attempt), so items 1-3 are compared.
    cand = run(
        "cand",
        [
            item("1", ["a"], True),
            item("2", ["a"], True),
            item("3", ["b"], False),
            item("4", [], False, error="429"),
        ],
        [
            *[call(i, "classifier", 600, 50) for i in "123"],
            *[call(i, "answer", 3000, 500) for i in "123"],
        ],
    )
    out = tr.compare(cand, BASE)
    assert out["items_compared"] == 3
    # both score acc@1 2/3 and PHR 2/3 on items 1-3: no change, accepted
    assert out["acceptance"]["accepted"] is True
    assert out["acceptance"]["checks"]["concept_accuracy@1"]["delta_pp"] == 0.0
    # classifier input 1000 -> 600 per turn: -40 %; total 4000 -> 3600: -10 %
    assert out["token_change"]["classifier"]["change_pct"] == -40.0
    assert out["token_change"]["total"]["change_pct"] == -10.0
    assert out["token_change"]["controller"]["change_pct"] is None


def test_compare_rejects_a_drop_over_two_points() -> None:
    cand = run(
        "worse",
        [
            item("1", ["a"], True),
            item("2", ["b"], True),
            item("3", ["b"], False),
            item("4", ["a"], True),
        ],
        [call(i, "classifier", 500, 50) for i in "1234"],
    )
    out = tr.compare(cand, BASE)
    # acc@1 3/4 -> 2/4: -25 pp
    assert out["acceptance"]["checks"]["concept_accuracy@1"]["delta_pp"] == -25.0
    assert out["acceptance"]["accepted"] is False


def test_retried_item_counts_only_its_final_attempt() -> None:
    cand = run(
        "retry",
        [item("1", [], False, error="429"), item("1", ["a"], True, attempt=2)],
        [call("1", "classifier", 999, 0), call("1", "classifier", 700, 10, attempt=2)],
    )
    s = tr.summarise_on(cand, {"1"})
    assert s["tokens_in"]["mean"] == 700


def test_tables_render_every_run_with_links() -> None:
    lines = tr.token_table([BASE]) + tr.role_table([BASE]) + tr.quality_table([BASE])
    text = "\n".join(lines)
    assert "../run-base/raw/items.jsonl" in text
    # input per turn: 4000 for every item: mean / median / p95 all 4,000
    assert "| base | 4 | 4,000 / 4,000 / 4,000 |" in text
    assert "75.0%" in text  # acc@1 3/4


def test_script_writes_summary_from_spec(tmp_path: Path, monkeypatch: Any) -> None:
    spec_mod = importlib.util.spec_from_file_location("token_report_script", REPO / "scripts" /
                                                      "token_report.py")  # fmt: skip
    assert spec_mod and spec_mod.loader
    mod = importlib.util.module_from_spec(spec_mod)
    spec_mod.loader.exec_module(mod)
    monkeypatch.setattr(mod, "REPORTS", tmp_path)
    for r in (BASE,):
        d = tmp_path / r.run_id / "raw"
        d.mkdir(parents=True)
        (d.parent / "manifest.json").write_text(json.dumps({"status": "complete"}))
        (d / "items.jsonl").write_text("\n".join(json.dumps(x) for x in r.items) + "\n")
        (d / "calls.jsonl").write_text("\n".join(json.dumps(x) for x in r.calls) + "\n")
    spec = {
        "title": "T",
        "out": "out",
        "runs": [{"label": "base", "run": "run-base"}, {"label": "same", "run": "run-base"}],
        "comparisons": [{"label": "noop", "run": "same", "baseline": "base"}],
        "sections": [{"heading": "Notes", "body": ["text"]}],
    }
    text, data = mod.build(spec)
    assert "**accepted**" in text and "## Notes" in text
    assert data["comparisons"][0]["items_compared"] == 4
