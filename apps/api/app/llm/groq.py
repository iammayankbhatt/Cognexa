"""Groq provider over its OpenAI-compatible Chat Completions HTTP API (plain httpx, no SDK).

Endpoint: POST {GROQ_BASE_URL}/chat/completions. JSON mode uses `response_format: json_object`
(the schema is also given in the system prompt, and the router validates the reply). Streaming
uses Server-Sent Events; usage arrives in the final chunk as `usage` or `x_groq.usage`, and is
estimated if neither is present.
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from app.llm.base import LLMProvider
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


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def schema_instruction(schema: dict[str, Any]) -> str:
    """The system message added to a JSON call (Groq's JSON mode does not take a schema)."""
    return "Reply with a single JSON object that matches this JSON Schema: " + json.dumps(
        schema, separators=(",", ":")
    )


def _meta(body: dict[str, Any], message: dict[str, Any] | None = None) -> dict[str, Any]:
    """The response's non-content fields (ids, service tier, x_groq, a reported reasoning effort)
    plus which fields the message carried, for the evaluation logs. Reasoning text is not kept."""
    meta = {k: v for k, v in body.items() if k not in ("choices", "usage")}
    if message is not None:
        meta["message_fields"] = sorted(message)
        meta["reasoning_chars"] = len(str(message.get("reasoning") or ""))
    return meta


def _usage_result(
    payload: dict[str, Any],
    text: str,
    model: str,
    usage: dict[str, Any],
    started: float,
    meta: dict[str, Any] | None = None,
) -> LLMResult:
    """Provider-reported usage (`usage`, with prompt-cache and reasoning details) beside the
    estimate. gpt-oss reasoning tokens are part of `completion_tokens`."""
    prompt_details = usage.get("prompt_tokens_details") or {}
    completion_details = usage.get("completion_tokens_details") or {}
    return measured(
        text=text,
        provider="groq",
        model=model,
        sent=[str(m["content"]) for m in payload["messages"]],
        reported_in=usage.get("prompt_tokens"),
        reported_out=usage.get("completion_tokens"),
        latency_ms=int((time.monotonic() - started) * 1000),
        cached_tokens=prompt_details.get("cached_tokens"),
        reasoning_tokens=completion_details.get("reasoning_tokens"),
    ).with_(provider_meta=meta or {})


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
        return str(body.get("error", {}).get("message") or body)[:300]
    except ValueError:
        return response.text[:300]


class GroqProvider(LLMProvider):
    name = "groq"

    def __init__(
        self,
        model: str,
        api_key: str | None,
        base_url: str = "https://api.groq.com/openai/v1",
        timeout_s: float = 30.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self._api_key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._client = client or httpx.AsyncClient(timeout=timeout_s)
        self._owns_client = client is None

    def _payload(
        self, messages: Sequence[Message], options: CallOptions, stream: bool
    ) -> dict[str, Any]:
        msgs = [{"role": m.role, "content": m.content} for m in messages]
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": msgs,
            "temperature": options.temperature,
            "max_completion_tokens": options.max_tokens,
        }
        if options.reasoning_effort:
            payload["reasoning_effort"] = options.reasoning_effort
        if options.json_schema is not None:
            payload["response_format"] = {"type": "json_object"}
            msgs.insert(0, {"role": "system", "content": schema_instruction(options.json_schema)})
        if stream:
            payload["stream"] = True
        return payload

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise ProviderUnavailableError("GROQ_API_KEY is not set", provider=self.name)
        return {"Authorization": f"Bearer {self._api_key}"}

    def _raise_for(self, response: httpx.Response) -> None:
        status = response.status_code
        if status < 400:
            return
        message = f"Groq HTTP {status}: {_error_message(response)}"
        if status == 429 or status >= 500 or status == 408:
            raise RetryableLLMError(
                message, provider=self.name, status=status, retry_after_s=_retry_after(response)
            )
        raise FatalLLMError(message, provider=self.name, status=status)

    async def complete(self, messages: Sequence[Message], options: CallOptions) -> LLMResult:
        headers = self._headers()
        started = time.monotonic()
        payload = self._payload(messages, options, stream=False)
        try:
            response = await self._client.post(self._url, json=payload, headers=headers)
        except (httpx.TimeoutException, httpx.TransportError) as e:
            raise RetryableLLMError(f"Groq request failed: {e!r}", provider=self.name) from e
        self._raise_for(response)
        try:
            body = response.json()
            message = body["choices"][0]["message"]
            text = message["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise RetryableLLMError("Groq returned an unexpected body", provider=self.name) from e
        model = str(body.get("model") or self.model)
        usage = body.get("usage") or {}
        return _usage_result(payload, text, model, usage, started, _meta(body, message))

    async def stream(
        self, messages: Sequence[Message], options: CallOptions
    ) -> AsyncIterator[StreamEvent]:
        headers = self._headers()
        started = time.monotonic()
        parts: list[str] = []
        usage: dict[str, Any] = {}
        model = self.model
        meta: dict[str, Any] = {}
        payload = self._payload(messages, options, stream=True)
        try:
            async with self._client.stream(
                "POST", self._url, json=payload, headers=headers
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    self._raise_for(response)
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    model = chunk.get("model") or model
                    if chunk.get("x_groq") or chunk.get("usage"):
                        meta = _meta(chunk)
                    usage = chunk.get("usage") or (chunk.get("x_groq") or {}).get("usage") or usage
                    for choice in chunk.get("choices") or []:
                        delta = (choice.get("delta") or {}).get("content")
                        if delta:
                            parts.append(delta)
                            yield TextDelta(delta)
        except (httpx.TimeoutException, httpx.TransportError) as e:
            raise RetryableLLMError(f"Groq stream failed: {e!r}", provider=self.name) from e
        yield StreamDone(_usage_result(payload, "".join(parts), str(model), usage, started, meta))

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
