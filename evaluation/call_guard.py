"""Wall-clock guard around the LLM router for evaluation runs (harness only).

A laptop that sleeps in the middle of a request leaves the call hanging for hours: httpx's read
timeout runs on a monotonic clock that does not count suspended time. This wrapper measures
wall-clock time (`time.time()`, which jumps forward after a sleep) and gives up on a call after
`timeout_s` (default 300 s). A timed-out call is retried once; if the retry also times out the
call raises `LLMError`, so the item is recorded as failed (and retried by the item loop), never
silently skipped. Every timeout is appended to `stalls.jsonl` next to the raw records.

It wraps `complete` and `stream` only and forwards everything else, so the pipeline, prompts and
flags are untouched.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from app.llm.errors import LLMError

DEFAULT_TIMEOUT_S = 300.0
POLL_S = 2.0


async def _await_wall(aw: Any, timeout_s: float) -> Any:
    """Await `aw`, raising TimeoutError when wall-clock time exceeds `timeout_s`."""
    task = asyncio.ensure_future(aw)
    start = time.time()
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=POLL_S)
            if done:
                return task.result()
            if time.time() - start > timeout_s:
                task.cancel()
                await asyncio.wait({task})  # let the cancellation finish before the caller moves on
                raise TimeoutError(f"no result after {time.time() - start:.0f} s (wall clock)")
    finally:
        if not task.done():
            task.cancel()


class GuardedLLM:
    def __init__(self, inner: Any, stall_log: Path, timeout_s: float = DEFAULT_TIMEOUT_S) -> None:
        self._inner = inner
        self._log = stall_log
        self.timeout_s = timeout_s
        self.stalls = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def _record(self, kind: str, attempt: int, final: bool) -> None:
        self.stalls += 1
        self._log.parent.mkdir(parents=True, exist_ok=True)
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "call": kind, "attempt": attempt,
               "timeout_s": self.timeout_s, "gave_up": final}  # fmt: skip
        with self._log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")

    async def complete(self, *args: Any, **kwargs: Any) -> Any:
        for attempt in (1, 2):
            try:
                return await _await_wall(self._inner.complete(*args, **kwargs), self.timeout_s)
            except TimeoutError:
                self._record("complete", attempt, attempt == 2)
        raise LLMError(f"model call timed out twice ({self.timeout_s:.0f} s each, wall clock)")

    async def stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        for attempt in (1, 2):
            started = time.time()
            agen = self._inner.stream(*args, **kwargs)
            emitted = False
            try:
                while True:
                    left = self.timeout_s - (time.time() - started)
                    if left <= 0:
                        raise TimeoutError
                    try:
                        item = await _await_wall(agen.__anext__(), left)
                    except StopAsyncIteration:
                        return
                    emitted = True
                    yield item
            except TimeoutError:
                self._record("stream", attempt, attempt == 2 or emitted)
                if emitted:  # partial output already went to the caller: do not restart
                    raise LLMError("model stream timed out after partial output") from None
            finally:
                with contextlib.suppress(RuntimeError):  # still unwinding after a cancelled read
                    await agen.aclose()
        raise LLMError(f"model stream timed out twice ({self.timeout_s:.0f} s each, wall clock)")
