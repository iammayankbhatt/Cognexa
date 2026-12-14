"""Per-call token log around the LLM router for scripts that have none (harness only).

Each `complete` call appends one line to `calls.jsonl`: the context set by the caller (item id, run,
metric), provider, model, provider-reported tokens (repair calls included, as the router merges
them), thinking tokens, latency and whether the reply came from the replay cache. The spending cap
(evaluation/cost_cap.py) reads these lines. Everything else is forwarded unchanged.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class LoggedLLM:
    def __init__(self, inner: Any, path: Path) -> None:
        self._inner = inner
        self._path = path
        self.ctx: dict[str, Any] = {}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    async def complete(self, *args: Any, **kwargs: Any) -> Any:
        res = await self._inner.complete(*args, **kwargs)
        rec = {
            **self.ctx, "provider": res.provider, "model": res.model,
            "tokens_in": res.tokens_in, "tokens_out": res.tokens_out,
            "reasoning_tokens": getattr(res, "reasoning_tokens", 0),
            "usage_reported": res.usage_reported, "latency_ms": res.latency_ms,
            "attempts": res.attempts, "replayed": bool(getattr(res, "replayed", False)),
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }  # fmt: skip
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
        return res
