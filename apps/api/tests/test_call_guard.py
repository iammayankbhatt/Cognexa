"""Wall-clock call guard of the evaluation harness (evaluation/call_guard.py)."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from evaluation import call_guard

from app.llm.errors import LLMError


class Inner:
    def __init__(self, hang_first: int) -> None:
        self.calls = 0
        self.hang_first = hang_first
        self.providers = ["p"]

    async def complete(self, *_a: object, **_k: object) -> str:
        self.calls += 1
        if self.calls <= self.hang_first:
            await asyncio.sleep(60)
        return "ok"

    async def stream(self, *_a: object, **_k: object):
        self.calls += 1
        if self.calls <= self.hang_first:
            await asyncio.sleep(60)
        yield "a"
        yield "b"


@pytest.fixture(autouse=True)
def fast_poll(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(call_guard, "POLL_S", 0.05)


async def test_one_stall_is_retried_and_logged(tmp_path: Path) -> None:
    g = call_guard.GuardedLLM(Inner(1), tmp_path / "raw" / "stalls.jsonl", timeout_s=0.3)
    assert await g.complete() == "ok"
    rows = [json.loads(x) for x in (tmp_path / "raw" / "stalls.jsonl").read_text().splitlines()]
    assert [(r["attempt"], r["gave_up"]) for r in rows] == [(1, False)]
    assert g.providers == ["p"]


async def test_two_stalls_raise_so_the_item_is_recorded_failed(tmp_path: Path) -> None:
    g = call_guard.GuardedLLM(Inner(2), tmp_path / "stalls.jsonl", timeout_s=0.2)
    with pytest.raises(LLMError):
        await g.complete()
    rows = (tmp_path / "stalls.jsonl").read_text().splitlines()
    assert len(rows) == 2 and json.loads(rows[1])["gave_up"] is True


async def test_stream_that_never_starts_is_retried(tmp_path: Path) -> None:
    g = call_guard.GuardedLLM(Inner(1), tmp_path / "stalls.jsonl", timeout_s=0.3)
    assert [x async for x in g.stream()] == ["a", "b"]
