"""Ollama provider: local models over Ollama's native HTTP API (plain httpx, no SDK).

Checked against the docs at https://docs.ollama.com/api and a live Ollama 0.40.21 server.

- chat:   POST {base}/api/chat. Streaming is NDJSON; the last line has `done: true` with
          `prompt_eval_count` / `eval_count`. A failure mid-stream arrives as `{"error": ...}`.
- JSON:   the JSON Schema goes straight into `format` (and into a system message, as the docs
          recommend).
- embed:  POST {base}/api/embed with `input` (a list) and `dimensions`.
- models: GET {base}/api/tags; per-model features: POST {base}/api/show.

The native API is used instead of the OpenAI-compatible one because only it can set the context
size (`options.num_ctx`); Ollama's 4096 default is too small for our retrieved context.

Thinking models: `/api/show` returns `thinking.values`. When a model cannot switch thinking off
(`values: [true]`, e.g. current qwen3), sending `think: false` leaks the reasoning into the answer
text, so for free text we send `think: true`, keep only `message.content`, and give the model
`thinking_budget` extra output tokens (reasoning counts against `num_predict`). JSON calls always
send `think: false`: the schema grammar keeps the reply clean and the call fast.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.llm.base import LLMProvider
from app.llm.embeddings import EmbeddingProvider
from app.llm.errors import FatalLLMError, ProviderUnavailableError, RetryableLLMError
from app.llm.types import (
    CallOptions,
    LLMResult,
    Message,
    StreamDone,
    StreamEvent,
    TextDelta,
    measured,
)

EMBED_BATCH = 32
PROBE_TIMEOUT_S = 5.0


def normalize_model(name: str) -> str:
    """`nomic-embed-text:latest` and `nomic-embed-text` are the same model: use the short form, so
    one model never ends up with two vector spaces or two cache keys."""
    return name.strip().removesuffix(":latest")


def _client(timeout_s: float) -> httpx.AsyncClient:
    # Connecting to a local server is instant or impossible; only generation is slow.
    return httpx.AsyncClient(timeout=httpx.Timeout(timeout_s, connect=PROBE_TIMEOUT_S))


def _error_text(response: httpx.Response) -> str:
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        return response.text[:300]
    if isinstance(error, dict):
        error = error.get("message")
    return str(error or response.text)[:300]


def _raise_for(response: httpx.Response, model: str) -> None:
    status = response.status_code
    if status < 400:
        return
    message = f"Ollama HTTP {status}: {_error_text(response)}"
    if status == 404:
        message += f" (pull it with: ollama pull {model})"
    if status in (408, 429) or status >= 500:
        raise RetryableLLMError(message, provider="ollama", status=status)
    raise FatalLLMError(message, provider="ollama", status=status)


def _translate(e: httpx.HTTPError, base_url: str, timeout_s: float) -> Exception:
    if isinstance(e, httpx.ConnectError | httpx.ConnectTimeout):
        return RetryableLLMError(f"Ollama is not reachable at {base_url}", provider="ollama")
    if isinstance(e, httpx.TimeoutException):
        # Retrying a generation that is too slow for the timeout only multiplies the wait.
        return FatalLLMError(
            f"Ollama did not answer within {timeout_s:.0f} s (raise OLLAMA_TIMEOUT_S, or use a "
            "smaller model)",
            provider="ollama",
        )
    return RetryableLLMError(f"Ollama request failed: {e!r}", provider="ollama")


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(
        self,
        model: str,
        base_url: str = "http://localhost:11434",
        timeout_s: float = 600.0,
        num_ctx: int = 8192,
        keep_alive: str = "30m",
        thinking_budget: int = 2048,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = normalize_model(model)
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.num_ctx = num_ctx
        self.keep_alive = keep_alive
        self.thinking_budget = max(0, thinking_budget)
        self._client = client or _client(timeout_s)
        self._owns_client = client is None
        self._think_values: list[Any] | None = None
        self._show_loaded = False

    def _require_model(self) -> None:
        if not self.model:
            raise ProviderUnavailableError("OLLAMA_CHAT_MODEL is not set", provider=self.name)

    async def _thinking_values(self) -> list[Any] | None:
        """`thinking.values` from /api/show, or None for a model without thinking support."""
        if not self._show_loaded:
            try:
                response = await self._client.post(
                    f"{self.base_url}/api/show", json={"model": self.model}
                )
            except httpx.HTTPError as e:
                raise _translate(e, self.base_url, self.timeout_s) from e
            _raise_for(response, self.model)
            try:
                thinking = response.json().get("thinking") or {}
                values = thinking.get("values")
            except (ValueError, AttributeError) as e:
                raise RetryableLLMError(
                    "Ollama returned an unexpected model description", provider=self.name
                ) from e
            self._think_values = list(values) if isinstance(values, list) else None
            self._show_loaded = True
        return self._think_values

    async def _payload(
        self, messages: Sequence[Message], options: CallOptions, stream: bool
    ) -> dict[str, Any]:
        self._require_model()
        values = await self._thinking_values()
        msgs = [{"role": m.role, "content": m.content} for m in messages]
        num_predict = options.max_tokens
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": msgs,
            "stream": stream,
            "keep_alive": self.keep_alive,
        }
        if options.json_schema is not None:
            payload["format"] = options.json_schema
            schema = json.dumps(options.json_schema, separators=(",", ":"))
            msgs.insert(
                0,
                {
                    "role": "system",
                    "content": "Reply with a single JSON object that matches this JSON Schema: "
                    + schema,
                },
            )
            if values is not None:
                payload["think"] = False
        elif values is not None:
            if False in values:
                payload["think"] = False
            else:
                payload["think"] = True
                num_predict += self.thinking_budget
        payload["options"] = {
            "temperature": options.temperature,
            "num_predict": num_predict,
            "num_ctx": self.num_ctx,
        }
        if "seed" in options.extra:
            payload["options"]["seed"] = options.extra["seed"]
        return payload

    def _result(
        self, payload: dict[str, Any], text: str, final: dict[str, Any], started: float
    ) -> LLMResult:
        if not text and final.get("done_reason") == "length":
            raise FatalLLMError(
                "Ollama used every output token before writing an answer "
                "(raise OLLAMA_THINKING_BUDGET)",
                provider=self.name,
            )
        # eval_count includes any thinking tokens; Ollama does not report them separately.
        return measured(
            text=text,
            provider=self.name,
            model=self.model,
            sent=[str(m["content"]) for m in payload["messages"]],
            reported_in=final.get("prompt_eval_count"),
            reported_out=final.get("eval_count"),
            latency_ms=int((time.monotonic() - started) * 1000),
        )

    async def complete(self, messages: Sequence[Message], options: CallOptions) -> LLMResult:
        started = time.monotonic()
        payload = await self._payload(messages, options, stream=False)
        try:
            response = await self._client.post(f"{self.base_url}/api/chat", json=payload)
        except httpx.HTTPError as e:
            raise _translate(e, self.base_url, self.timeout_s) from e
        _raise_for(response, self.model)
        try:
            body = response.json()
            text = str(body["message"]["content"] or "")
        except (ValueError, KeyError, TypeError) as e:
            raise RetryableLLMError("Ollama returned an unexpected body", provider=self.name) from e
        return self._result(payload, text, body, started)

    async def stream(
        self, messages: Sequence[Message], options: CallOptions
    ) -> AsyncIterator[StreamEvent]:
        started = time.monotonic()
        payload = await self._payload(messages, options, stream=True)
        parts: list[str] = []
        final: dict[str, Any] | None = None
        try:
            async with self._client.stream(
                "POST", f"{self.base_url}/api/chat", json=payload
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    _raise_for(response, self.model)
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        chunk = json.loads(line)
                        if "error" in chunk:
                            raise RetryableLLMError(
                                f"Ollama stream error: {str(chunk['error'])[:300]}",
                                provider=self.name,
                            )
                        # message.thinking is ignored on purpose: students see answers only
                        delta = (chunk.get("message") or {}).get("content")
                    except (ValueError, TypeError, AttributeError) as e:
                        raise RetryableLLMError(
                            "Ollama sent a malformed stream line", provider=self.name
                        ) from e
                    if delta:
                        parts.append(delta)
                        yield TextDelta(delta)
                    if chunk.get("done"):
                        final = chunk
                        break
        except httpx.HTTPError as e:
            raise _translate(e, self.base_url, self.timeout_s) from e
        if final is None:
            raise RetryableLLMError("Ollama stream ended early", provider=self.name)
        yield StreamDone(self._result(payload, "".join(parts), final, started))

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()


class OllamaEmbeddingProvider(EmbeddingProvider):
    """Local embeddings, L2-normalised. `embed` is for documents, `embed_queries` for questions:
    some models (nomic-embed-text) need a different task prefix for each."""

    name = "ollama"

    def __init__(
        self,
        model: str,
        dim: int,
        base_url: str = "http://localhost:11434",
        timeout_s: float = 600.0,
        keep_alive: str = "30m",
        document_prefix: str = "",
        query_prefix: str = "",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = normalize_model(model)
        self.dim = dim
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.keep_alive = keep_alive
        self.document_prefix = document_prefix
        self.query_prefix = query_prefix
        self._client = client or _client(timeout_s)
        self._owns_client = client is None

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return await self._embed([self.document_prefix + t for t in texts])

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return await self._embed([self.query_prefix + t for t in texts])

    async def _embed(self, inputs: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(inputs), EMBED_BATCH):
            batch = inputs[start : start + EMBED_BATCH]
            payload = {
                "model": self.model,
                "input": batch,
                "dimensions": self.dim,
                "keep_alive": self.keep_alive,
            }
            try:
                response = await self._client.post(f"{self.base_url}/api/embed", json=payload)
            except httpx.HTTPError as e:
                raise _translate(e, self.base_url, self.timeout_s) from e
            _raise_for(response, self.model)
            try:
                embeddings = [[float(v) for v in row] for row in response.json()["embeddings"]]
            except (ValueError, KeyError, TypeError) as e:
                raise RetryableLLMError(
                    "Ollama returned an unexpected body", provider=self.name
                ) from e
            if len(embeddings) != len(batch):
                raise RetryableLLMError(
                    f"Ollama returned {len(embeddings)} embeddings for {len(batch)} texts",
                    provider=self.name,
                )
            for values in embeddings:
                if len(values) != self.dim:
                    raise FatalLLMError(
                        f"model '{self.model}' returned {len(values)} dimensions, "
                        f"expected EMBEDDING_DIM={self.dim}",
                        provider=self.name,
                    )
                norm = math.sqrt(sum(v * v for v in values)) or 1.0
                vectors.append([v / norm for v in values])
        return vectors

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()


# ---------------------------------------------------------------- health


@dataclass(frozen=True)
class OllamaModel:
    name: str
    chat: bool
    embedding: bool


@dataclass(frozen=True)
class OllamaHealth:
    reachable: bool
    models: list[OllamaModel] = field(default_factory=list)
    reason: str | None = None  # why it is not reachable


async def ollama_health(base_url: str, client: httpx.AsyncClient | None = None) -> OllamaHealth:
    """Is the server up, and which models does it have? Never raises."""
    base = base_url.rstrip("/")
    http = client or httpx.AsyncClient(timeout=PROBE_TIMEOUT_S)
    try:
        response = await http.get(f"{base}/api/tags", timeout=PROBE_TIMEOUT_S)
        response.raise_for_status()
        models = []
        for item in response.json()["models"]:
            # `capabilities` is in 0.40's reply but not in the docs: without it, offer both uses
            capabilities = item.get("capabilities")
            models.append(
                OllamaModel(
                    name=normalize_model(str(item["name"])),
                    chat=capabilities is None or "completion" in capabilities,
                    embedding=capabilities is None or "embedding" in capabilities,
                )
            )
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return OllamaHealth(False, reason=f"Ollama is not reachable at {base}.")
    finally:
        if client is None:
            await http.aclose()
    return OllamaHealth(True, models=models)
