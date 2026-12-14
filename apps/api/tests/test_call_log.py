"""Per-call token log of the evaluation harness (evaluation/call_log.py)."""

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from evaluation.call_log import LoggedLLM


class _Router:
    def __init__(self) -> None:
        self.providers = ["p"]

    async def complete(self, *_a: object, **_k: object) -> SimpleNamespace:
        return SimpleNamespace(provider="gemini", model="m", tokens_in=10, tokens_out=5,
                               reasoning_tokens=0, usage_reported=True, latency_ms=3,
                               attempts=1, replayed=False)  # fmt: skip


def test_logs_each_call_with_context_and_forwards_attributes(tmp_path: Path) -> None:
    llm = LoggedLLM(_Router(), tmp_path / "calls.jsonl")
    llm.ctx = {"item_id": "ts-001", "run": "r"}
    res = asyncio.run(llm.complete([]))
    assert res.tokens_in == 10 and llm.providers == ["p"]
    rec = json.loads((tmp_path / "calls.jsonl").read_text(encoding="utf-8"))
    assert rec["item_id"] == "ts-001" and rec["tokens_out"] == 5 and rec["replayed"] is False
