"""Evaluation replay cache (F2, DEC-086): reuse a saved reply only for an IDENTICAL call.

A call is identified by a SHA-256 key over: provider, exact model id, call kind (complete / stream /
embed-document / embed-query), every message (role and full text) or input text, and every
parameter (temperature, max_tokens, JSON schema, reasoning effort, extra options, embedding
dimension). A saved reply is reused only when the key matches exactly, so a reply is never reused
for another model, another prompt or other parameters. Stores are split by provider and model.

The wrappers sit below the router (app/llm/router.py), so retries, repair calls and fallback work
as usual: each provider call is looked up on its own. Only successful calls are saved. Every reuse
is marked on the result (`replayed=True`, `replay_key`) and listed in the run's manifest by
scripts/token_profile.py. Tokens of a reused call count as tokens the configuration uses but not as
tokens spent; latency is the original call's.

Evaluation only: the API never builds these wrappers.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any, Literal

from app.llm.base import LLMProvider
from app.llm.embeddings import EmbeddingProvider
from app.llm.errors import FatalLLMError
from app.llm.types import CallOptions, LLMResult, Message, StreamDone, StreamEvent, TextDelta

KEY_VERSION = 1
Mode = Literal["record", "replay-only"]

# LLMResult fields saved and restored (everything that describes the call, not the parse)
_RESULT_FIELDS = (
    "text",
    "model",
    "tokens_in",
    "tokens_out",
    "latency_ms",
    "usage_reported",
    "est_tokens_in",
    "est_tokens_out",
    "prompt_chars",
    "completion_chars",
    "prompt_messages",
    "cached_tokens",
    "reasoning_tokens",
    "provider_meta",
)


class ReplayMiss(FatalLLMError):
    """replay-only mode and no saved reply for this exact call."""


def _digest(body: dict[str, Any]) -> str:
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def chat_key(
    provider: str, model: str, kind: str, messages: Sequence[Message], options: CallOptions
) -> str:
    return _digest(
        {
            "v": KEY_VERSION,
            "provider": provider,
            "model": model,
            "kind": kind,
            "messages": [[m.role, m.content] for m in messages],
            "temperature": options.temperature,
            "max_tokens": options.max_tokens,
            "json_schema": options.json_schema,
            "reasoning_effort": options.reasoning_effort,
            "extra": options.extra,
        }
    )


def embed_key(provider: str, model: str, dim: int, kind: str, text: str) -> str:
    return _digest(
        {
            "v": KEY_VERSION,
            "provider": provider,
            "model": model,
            "dim": dim,
            "kind": kind,
            "text": text,
        }
    )


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)


class ReplayStore:
    """Append-only JSONL files, one per (provider, model): <root>/<provider>/<model>.jsonl."""

    def __init__(self, root: Path, run_id: str) -> None:
        self.root = root
        self.run_id = run_id
        self._loaded: dict[Path, dict[str, dict[str, Any]]] = {}

    def path(self, provider: str, model: str) -> Path:
        return self.root / _safe(provider) / f"{_safe(model)}.jsonl"

    def _table(self, provider: str, model: str) -> dict[str, dict[str, Any]]:
        path = self.path(provider, model)
        if path not in self._loaded:
            table: dict[str, dict[str, Any]] = {}
            if path.exists():
                for line in path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        rec = json.loads(line)
                        table.setdefault(rec["key"], rec)  # the first saved reply wins
            self._loaded[path] = table
        return self._loaded[path]

    def get(self, provider: str, model: str, key: str) -> dict[str, Any] | None:
        return self._table(provider, model).get(key)

    def put(self, provider: str, model: str, record: dict[str, Any]) -> None:
        table = self._table(provider, model)
        if record["key"] in table:
            return
        record = {
            **record,
            "provider": provider,
            "model_id": model,
            "source_run": self.run_id,
            "created": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        }
        path = self.path(provider, model)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        table[record["key"]] = record

    def source(self, provider: str, model: str, key: str) -> dict[str, str] | None:
        rec = self.get(provider, model, key)
        if rec is None:
            return None
        return {"source_run": rec["source_run"], "source_created": rec["created"]}


class ReplayProvider(LLMProvider):
    """A chat provider whose identical calls are answered from the store."""

    def __init__(self, inner: LLMProvider, store: ReplayStore, mode: Mode = "record") -> None:
        self.inner = inner
        self.store = store
        self.mode = mode
        self.name = inner.name
        self.model = inner.model

    def _restore(self, rec: dict[str, Any], key: str) -> LLMResult:
        r = rec["result"]
        return LLMResult(
            provider=self.name,
            replayed=True,
            replay_key=key,
            **{f: r[f] for f in _RESULT_FIELDS if f in r},
        )

    def _save(self, key: str, kind: str, messages: Sequence[Message], options: CallOptions,
              result: LLMResult) -> None:  # fmt: skip
        self.store.put(
            self.name,
            self.model,
            {
                "key": key,
                "kind": kind,
                "request": {
                    "messages": [{"role": m.role, "content": m.content} for m in messages],
                    "temperature": options.temperature,
                    "max_tokens": options.max_tokens,
                    "json_schema": options.json_schema,
                    "reasoning_effort": options.reasoning_effort,
                    "extra": options.extra,
                },
                "result": {f: getattr(result, f) for f in _RESULT_FIELDS},
            },
        )

    def _miss(self) -> ReplayMiss:
        return ReplayMiss(
            "replay-only: no saved reply for this exact call", provider=self.name, status=None
        )

    async def complete(self, messages: Sequence[Message], options: CallOptions) -> LLMResult:
        key = chat_key(self.name, self.model, "complete", messages, options)
        rec = self.store.get(self.name, self.model, key)
        if rec is not None:
            return self._restore(rec, key)
        if self.mode == "replay-only":
            raise self._miss()
        result = await self.inner.complete(messages, options)
        self._save(key, "complete", messages, options, result)
        return result.with_(replay_key=key)

    async def stream(
        self, messages: Sequence[Message], options: CallOptions
    ) -> AsyncIterator[StreamEvent]:
        key = chat_key(self.name, self.model, "stream", messages, options)
        rec = self.store.get(self.name, self.model, key)
        if rec is not None:
            result = self._restore(rec, key)
            if result.text:
                yield TextDelta(result.text)
            yield StreamDone(result)
            return
        if self.mode == "replay-only":
            raise self._miss()
        async for event in self.inner.stream(messages, options):
            if isinstance(event, StreamDone):
                self._save(key, "stream", messages, options, event.result)
                yield StreamDone(event.result.with_(replay_key=key))
            else:
                yield event

    async def aclose(self) -> None:
        await self.inner.aclose()


class ReplayEmbeddings(EmbeddingProvider):
    """An embedding provider whose identical texts are answered from the store (per text)."""

    def __init__(self, inner: EmbeddingProvider, store: ReplayStore, mode: Mode = "record") -> None:
        self.inner = inner
        self.store = store
        self.mode = mode
        self.name = inner.name
        self.model = inner.model
        self.dim = inner.dim
        self.reused = 0
        self.embedded = 0
        self.misses = 0  # replay-only texts without a saved vector

    async def _vectors(self, texts: list[str], kind: str) -> list[list[float]]:
        keys = [embed_key(self.name, self.model, self.dim, kind, t) for t in texts]
        found = {k: self.store.get(self.name, self.model, k) for k in keys}
        todo = [t for t, k in zip(texts, keys, strict=True) if found[k] is None]
        if todo:
            if self.mode == "replay-only":
                # Callers may catch this and fall back (the classifier does), so it is also
                # counted: token_profile fails the attempt when the count grows.
                self.misses += len(todo)
                raise RuntimeError("replay-only: no saved embedding for some texts")
            fresh = await (
                self.inner.embed_queries(todo) if kind == "query" else self.inner.embed(todo)
            )
            for text, vec in zip(todo, fresh, strict=True):
                k = embed_key(self.name, self.model, self.dim, kind, text)
                self.store.put(self.name, self.model, {"key": k, "kind": f"embed-{kind}",
                                                       "text": text, "vector": vec})  # fmt: skip
        self.embedded += len(todo)
        self.reused += len(texts) - len(todo)
        out = []
        for k in keys:
            rec = self.store.get(self.name, self.model, k)
            assert rec is not None
            out.append(list(rec["vector"]))
        return out

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await self._vectors(texts, "document")

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return await self._vectors(texts, "query")

    async def aclose(self) -> None:
        await self.inner.aclose()
