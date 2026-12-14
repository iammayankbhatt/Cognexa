"""Spending cap for paid evaluation runs (evaluation/cost_cap.py): counts real calls only."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from evaluation import cost_cap

CAP = {
    "group": "-gemini-g", "usd_per_1m_input": 1.0, "usd_per_1m_output": 4.0,
    "inr_per_usd": 100.0, "cap_inr": 250,
}  # fmt: skip


def _calls(root: Path, run: str, rows: list[dict]) -> None:
    raw = root / run / "raw"
    raw.mkdir(parents=True)
    (raw / "calls.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
    )


def test_counts_real_calls_across_runs_and_skips_replayed_and_other_runs(tmp_path: Path) -> None:
    _calls(tmp_path, "20261213-gemini-g2", [
        {"tokens_in": 1_000_000, "tokens_out": 100_000, "replayed": False},
        {"tokens_in": 5_000_000, "tokens_out": 5_000_000, "replayed": True},
    ])  # fmt: skip
    _calls(tmp_path, "20261213-gemini-g1", [{"tokens_in": 0, "tokens_out": 250_000}])
    _calls(tmp_path, "20261213-groq-g2", [{"tokens_in": 9_000_000, "tokens_out": 9_000_000}])
    s = cost_cap.status(tmp_path, CAP)
    assert s["tokens_in"] == 1_000_000 and s["tokens_out"] == 350_000
    assert s["usd"] == 2.4 and s["inr"] == 240.0 and s["reached"] is False


def test_cap_reached(tmp_path: Path) -> None:
    _calls(tmp_path, "20261213-gemini-g2", [{"tokens_in": 0, "tokens_out": 700_000}])
    assert cost_cap.status(tmp_path, CAP)["reached"] is True
