"""Evaluation replay cache (evaluation/replay.py, DEC-086): a saved reply is reused only for an
identical call (provider, exact model, every message, every parameter), never otherwise."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evaluation.replay import (  # noqa: E402
    ReplayEmbeddings,
    ReplayMiss,
    ReplayProvider,
    ReplayStore,
)

from app.llm.embeddings import FakeEmbeddingProvider  # noqa: E402
from app.llm.fake import FakeProvider  # noqa: E402
from app.llm.types import CallOptions, LLMResult, Message, StreamDone, TextDelta  # noqa: E402

MSGS = [Message("system", "You classify."), Message("user", "<question>What is a BST?</question>")]


class Counting(FakeProvider):
    def __init__(self, model: str = "fake-model") -> None:
        super().__init__(model=model)
        self.n = 0

    async def complete(self, messages: Sequence[Message], options: CallOptions) -> LLMResult:
        self.n += 1
        return await super().complete(messages, options)


def store(tmp_path: Path, run: str = "run-a") -> ReplayStore:
    return ReplayStore(tmp_path / "replay", run)


async def test_identical_call_is_replayed_with_its_original_usage(tmp_path: Path) -> None:
    inner = Counting()
    p = ReplayProvider(inner, store(tmp_path))
    opts = CallOptions(temperature=0.0, max_tokens=300)
    first = await p.complete(MSGS, opts)
    # a new process (new store object, new run) reads the saved reply back
    q = ReplayProvider(inner, store(tmp_path, "run-b"))
    again = await q.complete(MSGS, opts)
    assert inner.n == 1
    assert not first.replayed and again.replayed
    assert again.text == first.text and again.tokens_in == first.tokens_in
    assert again.replay_key == first.replay_key != ""
    src = q.store.source("fake", "fake-model", again.replay_key)
    assert src is not None and src["source_run"] == "run-a"


@pytest.mark.parametrize(
    "change",
    [
        {"temperature": 0.2},
        {"max_tokens": 301},
        {"reasoning_effort": "low"},
        {"json_schema": {"type": "object"}},
        {"extra": {"seed": 1}},
    ],
)
async def test_any_parameter_change_is_a_new_call(tmp_path: Path, change: dict) -> None:  # type: ignore[type-arg]
    inner = Counting()
    p = ReplayProvider(inner, store(tmp_path))
    base = {"temperature": 0.0, "max_tokens": 300}
    await p.complete(MSGS, CallOptions(**base))
    other = await p.complete(MSGS, CallOptions(**{**base, **change}))
    assert inner.n == 2 and not other.replayed


async def test_prompt_change_and_other_model_are_never_replayed(tmp_path: Path) -> None:
    s = store(tmp_path)
    a = ReplayProvider(Counting("model-a"), s)
    await a.complete(MSGS, CallOptions())
    edited = [MSGS[0], Message("user", MSGS[1].content + " ")]  # one character more
    assert not (await a.complete(edited, CallOptions())).replayed
    b_inner = Counting("model-b")
    b = ReplayProvider(b_inner, s)
    assert not (await b.complete(MSGS, CallOptions())).replayed
    assert b_inner.n == 1
    assert s.path("fake", "model-a") != s.path("fake", "model-b")


async def test_replay_only_raises_on_a_miss_and_spends_nothing(tmp_path: Path) -> None:
    inner = Counting()
    p = ReplayProvider(inner, store(tmp_path), mode="replay-only")
    with pytest.raises(ReplayMiss):
        await p.complete(MSGS, CallOptions())
    assert inner.n == 0


async def test_streamed_call_is_replayed_as_a_stream(tmp_path: Path) -> None:
    p = ReplayProvider(FakeProvider(), store(tmp_path))
    events = [e async for e in p.stream(MSGS, CallOptions())]
    done = events[-1]
    assert isinstance(done, StreamDone) and not done.result.replayed
    again = [e async for e in p.stream(MSGS, CallOptions())]
    assert isinstance(again[0], TextDelta) and isinstance(again[-1], StreamDone)
    assert again[-1].result.replayed and again[-1].result.text == done.result.text
    # a streamed reply is not reused for a non-streamed call (different call kind)
    assert not (await p.complete(MSGS, CallOptions())).replayed


async def test_embeddings_are_replayed_per_text_and_kind(tmp_path: Path) -> None:
    s = store(tmp_path)
    e = ReplayEmbeddings(FakeEmbeddingProvider(dim=16), s)
    v1 = await e.embed(["binary search tree", "heap"])
    assert e.embedded == 2 and e.reused == 0
    v2 = await e.embed(["heap", "binary search tree"])
    assert e.reused == 2 and v2 == [v1[1], v1[0]]
    await e.embed_queries(["heap"])  # a query is a different kind: embedded again
    assert e.embedded == 3
    off = ReplayEmbeddings(FakeEmbeddingProvider(dim=16), s, mode="replay-only")
    with pytest.raises(RuntimeError):
        await off.embed(["trie"])
    assert off.misses == 1
