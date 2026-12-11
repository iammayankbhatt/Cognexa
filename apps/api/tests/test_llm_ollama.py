"""OllamaProvider against a mocked HTTP server, plus the router with Ollama in every position."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from app.core.config import Settings
from app.llm.embeddings import EmbeddingProviderUnavailableError, get_embedding_provider
from app.llm.errors import (
    AllProvidersFailedError,
    FatalLLMError,
    ProviderUnavailableError,
    RetryableLLMError,
)
from app.llm.fake import FakeProvider
from app.llm.ollama import OllamaEmbeddingProvider, OllamaProvider, ollama_health
from app.llm.pricing import estimate_cost
from app.llm.registry import build_judge_router, build_router
from app.llm.router import LLMRouter
from app.llm.types import CallOptions, Message, StreamDone, TextDelta

BASE = "http://ollama.test:11434"
MESSAGES = [Message("system", "Be brief."), Message("user", "hi")]
Handler = Callable[[httpx.Request], httpx.Response]


class Pong(BaseModel):
    answer: str


def final(content: str, **extra: Any) -> dict[str, Any]:
    return {
        "model": "tiny:1b",
        "message": {"role": "assistant", "content": content},
        "done": True,
        "done_reason": "stop",
        "prompt_eval_count": 11,
        "eval_count": 5,
        **extra,
    }


class Server:
    """A fake Ollama: /api/show reports `thinking`, /api/chat answers with `chat`."""

    def __init__(self, chat: Handler, thinking: list[Any] | None = None) -> None:
        self.chat = chat
        self.thinking = thinking
        self.bodies: list[dict[str, Any]] = []
        self.shows = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            self.shows += 1
            body: dict[str, Any] = {"capabilities": ["completion"]}
            if self.thinking is not None:
                body["thinking"] = {"values": self.thinking}
            return httpx.Response(200, json=body)
        self.bodies.append(json.loads(request.content))
        return self.chat(request)


def provider(server: Server, **kwargs: Any) -> OllamaProvider:
    client = httpx.AsyncClient(transport=httpx.MockTransport(server))
    return OllamaProvider("tiny:1b", BASE, client=client, **kwargs)


def reply(body: Any, status: int = 200) -> Handler:
    return lambda _: httpx.Response(status, json=body)


def ndjson(*lines: Any) -> Handler:
    text = "".join((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines)
    return lambda _: httpx.Response(200, content=text.encode())


def raising(error: type[httpx.HTTPError]) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error("boom", request=request)  # type: ignore[call-arg]

    return handler


async def collect(p: OllamaProvider) -> tuple[list[str], list[StreamDone]]:
    deltas: list[str] = []
    done: list[StreamDone] = []
    async for event in p.stream(MESSAGES, CallOptions()):
        if isinstance(event, TextDelta):
            deltas.append(event.text)
        else:
            done.append(event)
    return deltas, done


# ------------------------------------------------------------------ complete


async def test_complete_success_reads_text_and_token_counts() -> None:
    server = Server(reply(final("pong")))
    r = await provider(server, num_ctx=4321, keep_alive="1m").complete(
        MESSAGES, CallOptions(temperature=0.1, max_tokens=50)
    )
    assert (r.text, r.provider, r.model) == ("pong", "ollama", "tiny:1b")
    assert (r.tokens_in, r.tokens_out) == (11, 5)
    sent = server.bodies[0]
    assert sent["stream"] is False and sent["keep_alive"] == "1m"
    assert sent["options"] == {"temperature": 0.1, "num_predict": 50, "num_ctx": 4321}
    assert "think" not in sent  # the model has no thinking metadata
    assert "format" not in sent


async def test_model_that_cannot_stop_thinking_gets_a_budget_and_reasoning_is_dropped() -> None:
    body = final("answer")
    body["message"]["thinking"] = "Hmm, let me think about it"
    server = Server(reply(body), thinking=[True])
    p = provider(server, thinking_budget=1000)
    r = await p.complete(MESSAGES, CallOptions(max_tokens=50))
    assert r.text == "answer"
    assert server.bodies[0]["think"] is True
    assert server.bodies[0]["options"]["num_predict"] == 1050
    await p.complete(MESSAGES, CallOptions())
    assert server.shows == 1  # model features are read once


async def test_thinking_is_switched_off_when_the_model_allows_it() -> None:
    server = Server(reply(final("ok")), thinking=[False, True])
    await provider(server).complete(MESSAGES, CallOptions(max_tokens=50))
    assert server.bodies[0]["think"] is False
    assert server.bodies[0]["options"]["num_predict"] == 50


async def test_json_mode_sends_the_schema_as_format_without_thinking() -> None:
    server = Server(reply(final('{"answer": "pong"}')), thinking=[True])
    schema = Pong.model_json_schema()
    await provider(server).complete(MESSAGES, CallOptions(json_schema=schema, max_tokens=40))
    sent = server.bodies[0]
    assert sent["format"] == schema
    assert sent["think"] is False and sent["options"]["num_predict"] == 40
    assert "JSON Schema" in sent["messages"][0]["content"]


async def test_router_parses_json_and_repairs_one_malformed_reply() -> None:
    replies = iter(["{not json", '{"answer": "pong"}'])
    server = Server(lambda _: httpx.Response(200, json=final(next(replies))))
    result = await LLMRouter([provider(server)]).complete(MESSAGES, schema=Pong)
    assert result.data == Pong(answer="pong")
    assert result.tokens_in == 22  # both calls are counted
    assert result.est_cost_usd == 0.0


async def test_malformed_json_twice_fails_the_provider() -> None:
    server = Server(reply(final("still not json")))
    with pytest.raises(AllProvidersFailedError, match="not valid JSON"):
        await LLMRouter([provider(server)]).complete(MESSAGES, schema=Pong)


@pytest.mark.parametrize(
    ("handler", "error", "message"),
    [
        (raising(httpx.ReadTimeout), FatalLLMError, "did not answer within"),
        (raising(httpx.ConnectError), RetryableLLMError, "not reachable"),
        (raising(httpx.ConnectTimeout), RetryableLLMError, "not reachable"),
        (reply({"error": "model 'tiny:1b' not found"}, 404), FatalLLMError, "ollama pull tiny"),
        (reply({"error": "busy"}, 503), RetryableLLMError, "busy"),
        (reply({"error": "bad"}, 400), FatalLLMError, "bad"),
        (lambda _: httpx.Response(200, content=b"<html>"), RetryableLLMError, "unexpected body"),
        (reply({"done": True}), RetryableLLMError, "unexpected body"),
    ],
)
async def test_failures_become_llm_errors(
    handler: Handler, error: type[Exception], message: str
) -> None:
    with pytest.raises(error, match=message):
        await provider(Server(handler)).complete(MESSAGES, CallOptions())


async def test_running_out_of_tokens_before_answering_is_an_error() -> None:
    server = Server(reply(final("", done_reason="length")), thinking=[True])
    with pytest.raises(FatalLLMError, match="OLLAMA_THINKING_BUDGET"):
        await provider(server).complete(MESSAGES, CallOptions())


async def test_missing_model_name_is_reported_when_called() -> None:
    p = OllamaProvider("", BASE)
    with pytest.raises(ProviderUnavailableError, match="OLLAMA_CHAT_MODEL"):
        await p.complete(MESSAGES, CallOptions())
    await p.aclose()


# ------------------------------------------------------------------ stream


async def test_stream_yields_content_only_then_usage() -> None:
    server = Server(
        ndjson(
            {"message": {"content": "", "thinking": "secret reasoning"}, "done": False},
            {"message": {"content": "Hel"}, "done": False},
            {"message": {"content": "lo"}, "done": False},
            final("", prompt_eval_count=30, eval_count=9),
        ),
        thinking=[True],
    )
    deltas, done = await collect(provider(server))
    assert deltas == ["Hel", "lo"]
    assert done[0].result.text == "Hello"
    assert (done[0].result.tokens_in, done[0].result.tokens_out) == (30, 9)
    assert server.bodies[0]["stream"] is True


@pytest.mark.parametrize(
    ("handler", "error", "message"),
    [
        (ndjson({"message": {"content": "a"}, "done": False}), RetryableLLMError, "ended early"),
        (ndjson({"error": "out of memory"}), RetryableLLMError, "out of memory"),
        (ndjson("{broken"), RetryableLLMError, "malformed"),
        (reply({"error": "nope"}, 404), FatalLLMError, "nope"),
        (raising(httpx.ReadTimeout), FatalLLMError, "did not answer within"),
    ],
)
async def test_stream_failures(handler: Handler, error: type[Exception], message: str) -> None:
    with pytest.raises(error, match=message):
        await collect(provider(Server(handler)))


# ------------------------------------------------------------------ embeddings


def embedder(handler: Handler, dim: int = 4) -> OllamaEmbeddingProvider:
    return OllamaEmbeddingProvider(
        "embedder:latest",
        dim,
        BASE,
        document_prefix="search_document: ",
        query_prefix="search_query: ",
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


async def test_embeddings_use_task_prefixes_and_are_normalised() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append(body)
        return httpx.Response(200, json={"embeddings": [[3, 4, 0, 0]] * len(body["input"])})

    e = embedder(handler)
    assert e.model == "embedder"  # ":latest" is dropped: one model, one vector space
    docs = await e.embed(["a"] * 40)
    await e.embed_queries(["b"])
    assert len(docs) == 40 and docs[0] == [0.6, 0.8, 0.0, 0.0]
    assert math.isclose(sum(v * v for v in docs[0]), 1.0)
    assert [len(b["input"]) for b in sent] == [32, 8, 1]
    assert sent[0]["input"][0] == "search_document: a"
    assert sent[2]["input"] == ["search_query: b"]
    assert sent[0]["dimensions"] == 4


async def test_embedding_with_the_wrong_size_is_refused() -> None:
    with pytest.raises(FatalLLMError, match="returned 3 dimensions, expected EMBEDDING_DIM=4"):
        await embedder(reply({"embeddings": [[1, 2, 3]]})).embed(["a"])


@pytest.mark.parametrize(
    ("handler", "error"),
    [
        (raising(httpx.ConnectError), RetryableLLMError),
        (reply({"nope": 1}), RetryableLLMError),
        (reply({"embeddings": []}), RetryableLLMError),
        (reply({"error": "not found"}, 404), FatalLLMError),
    ],
)
async def test_embedding_failures(handler: Handler, error: type[Exception]) -> None:
    with pytest.raises(error):
        await embedder(handler).embed(["a"])


# ------------------------------------------------------------------ health


async def test_health_lists_models_by_capability() -> None:
    tags = {
        "models": [
            {"name": "tiny:1b", "capabilities": ["completion"]},
            {"name": "embedder:latest", "capabilities": ["embedding"]},
        ]
    }
    client = httpx.AsyncClient(transport=httpx.MockTransport(reply(tags)))
    health = await ollama_health(BASE, client)
    assert health.reachable and health.reason is None
    assert [(m.name, m.chat, m.embedding) for m in health.models] == [
        ("tiny:1b", True, False),
        ("embedder", False, True),
    ]


@pytest.mark.parametrize("handler", [raising(httpx.ConnectError), reply({}, 500), reply({})])
async def test_health_reports_not_reachable_without_raising(handler: Handler) -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    health = await ollama_health(BASE, client)
    assert not health.reachable
    assert health.reason == f"Ollama is not reachable at {BASE}."


# ------------------------------------------------------------------ registry and pricing


def settings(**kwargs: Any) -> Settings:
    base: dict[str, Any] = {
        "ollama_chat_model": "tiny:1b",
        "ollama_embed_model": "embedder",
        "llm_primary_provider": "fake",
        "llm_primary_model": "fake-model",
        "llm_fallback_provider": None,
        "llm_fallback_model": None,
        "llm_judge_provider": "fake",
        "llm_judge_model": "fake-model",
        "embedding_provider": "fake",
        "embedding_model": "fake-embedding",
    }
    return Settings(_env_file=None, **{**base, **kwargs})


def names(router: LLMRouter) -> list[str]:
    return [f"{p.name}:{p.model}" for p in router.providers]


def test_ollama_is_valid_in_every_role() -> None:
    s = settings(
        llm_primary_provider="ollama",
        llm_fallback_provider="ollama",
        llm_fallback_model="other:2b",
        llm_judge_provider="ollama",
        llm_judge_model="",
        embedding_provider="ollama",
    )
    assert names(build_router(s)) == ["ollama:tiny:1b", "ollama:other:2b"]
    assert names(build_judge_router(s)) == ["ollama:tiny:1b"]
    e = get_embedding_provider(s)
    assert (e.name, e.model, e.dim) == ("ollama", "embedder", 768)


def test_ollama_fallback_without_a_model_name_uses_the_ollama_model() -> None:
    s = settings(llm_fallback_provider="ollama")
    assert names(build_router(s)) == ["fake:fake-model", "ollama:tiny:1b"]


def test_ollama_embeddings_need_a_model() -> None:
    s = settings(embedding_provider="ollama", ollama_embed_model=None)
    with pytest.raises(EmbeddingProviderUnavailableError, match="OLLAMA_EMBED_MODEL"):
        get_embedding_provider(s)


def test_local_calls_cost_nothing() -> None:
    assert estimate_cost("tiny:1b", 1000, 1000, provider="ollama") == 0.0
    assert estimate_cost("tiny:1b", 1000, 1000, provider="groq") > 0


# ------------------------------------------------------------------ router with ollama


async def no_sleep(_: float) -> None:
    return None


def down() -> OllamaProvider:
    return provider(Server(raising(httpx.ConnectError)))


def up(text: str = "local answer") -> OllamaProvider:
    return provider(Server(reply(final(text))))


async def test_fallback_takes_over_when_ollama_is_down_and_the_breaker_opens() -> None:
    cloud = FakeProvider(name="cloud", script=["one", "two"])
    router = LLMRouter([down(), cloud], sleep=no_sleep, breaker_threshold=3)
    first = await router.complete(MESSAGES)
    assert (first.provider, first.fallback_used, first.text) == ("cloud", True, "one")
    assert router.breaker(router.providers[0]).is_open
    second = await router.complete(MESSAGES)
    assert second.attempts == 1  # Ollama is skipped while its breaker is open


async def test_ollama_as_fallback_takes_over_from_a_failing_primary() -> None:
    primary = FakeProvider(name="cloud", script=[FatalLLMError("bad key", status=401)])
    result = await LLMRouter([primary, up()], sleep=no_sleep).complete(MESSAGES)
    assert (result.provider, result.fallback_used, result.text) == ("ollama", True, "local answer")


async def test_stream_falls_back_before_the_first_token() -> None:
    cloud = FakeProvider(name="cloud", script=["from the cloud"])
    events = [e async for e in LLMRouter([down(), cloud], sleep=no_sleep).stream(MESSAGES)]
    done = events[-1]
    assert isinstance(done, StreamDone)
    assert done.result.provider == "cloud" and done.result.fallback_used


async def test_judge_only_router_on_a_dead_ollama_fails_cleanly() -> None:
    with pytest.raises(AllProvidersFailedError, match="not reachable"):
        await LLMRouter([down()], sleep=no_sleep).complete(MESSAGES)
