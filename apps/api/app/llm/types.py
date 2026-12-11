"""Value types shared by every LLM provider and the router."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class Message:
    role: Role
    content: str


CallRole = Literal["", "classifier", "controller", "answer", "judge"]


@dataclass(frozen=True)
class LLMResult:
    """One completed model call (or a cache hit, then `cached` is True and tokens are 0).

    `tokens_in` / `tokens_out` are what the provider reported when `usage_reported` is True (the
    ground truth used for metering), otherwise the 4-chars-per-token estimate. `est_tokens_in` /
    `est_tokens_out` always hold that estimate, and `prompt_chars` / `completion_chars` the sizes
    it was computed from, so the estimate can be checked and calibrated against real counts
    (app/llm/tokens.py). `cached_tokens` is the part of the prompt the provider served from its
    prompt cache; `reasoning_tokens` the hidden reasoning included in `tokens_out`.
    """

    text: str
    provider: str
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    data: Any = None  # parsed and validated JSON when a schema was requested
    est_cost_usd: float = 0.0
    cached: bool = False
    attempts: int = 1  # provider calls made, including retries, repairs and fallback
    fallback_used: bool = False
    usage_reported: bool = False
    est_tokens_in: int = 0
    est_tokens_out: int = 0
    prompt_chars: int = 0
    completion_chars: int = 0
    prompt_messages: int = 0
    cached_tokens: int = 0
    reasoning_tokens: int = 0
    role: CallRole = ""  # what the call was for; set by the caller (pipeline, grader, judge)
    # Evaluation replay (evaluation/replay.py): the reply was reused from an earlier identical call
    # (same provider, model, messages and parameters), so no tokens were spent on it now.
    replayed: bool = False
    replay_key: str = ""
    # Non-content fields of the provider's response (ids, service tier, anything it reports about
    # the request such as a reasoning effort), kept for the evaluation logs.
    provider_meta: dict[str, Any] = field(default_factory=dict)

    def with_(self, **changes: Any) -> LLMResult:
        return replace(self, **changes)

    def merged(self, later: LLMResult) -> LLMResult:
        """`later` (a repair call) with this call's usage added: both were paid for."""
        return later.with_(
            tokens_in=self.tokens_in + later.tokens_in,
            tokens_out=self.tokens_out + later.tokens_out,
            latency_ms=self.latency_ms + later.latency_ms,
            usage_reported=self.usage_reported and later.usage_reported,
            est_tokens_in=self.est_tokens_in + later.est_tokens_in,
            est_tokens_out=self.est_tokens_out + later.est_tokens_out,
            prompt_chars=self.prompt_chars + later.prompt_chars,
            completion_chars=self.completion_chars + later.completion_chars,
            prompt_messages=self.prompt_messages + later.prompt_messages,
            cached_tokens=self.cached_tokens + later.cached_tokens,
            reasoning_tokens=self.reasoning_tokens + later.reasoning_tokens,
            replayed=self.replayed and later.replayed,
        )


def measured(
    *,
    text: str,
    provider: str,
    model: str,
    sent: Sequence[str],
    reported_in: int | None,
    reported_out: int | None,
    latency_ms: int,
    cached_tokens: int | None = None,
    reasoning_tokens: int | None = None,
) -> LLMResult:
    """A result with both the provider's usage (when it gave one) and the 4-chars estimate.

    `sent` is the text of every message actually sent (including any JSON-schema instruction a
    provider adds), so the estimate covers the same prompt the provider counted."""
    prompt_chars = sum(len(s) for s in sent)
    est_in = estimate_tokens_for_chars(prompt_chars)
    est_out = estimate_tokens(text)
    reported = bool(reported_in) and reported_out is not None
    return LLMResult(
        text=text,
        provider=provider,
        model=model,
        tokens_in=int(reported_in) if reported and reported_in else est_in,
        tokens_out=int(reported_out) if reported and reported_out is not None else est_out,
        latency_ms=latency_ms,
        usage_reported=reported,
        est_tokens_in=est_in,
        est_tokens_out=est_out,
        prompt_chars=prompt_chars,
        completion_chars=len(text),
        prompt_messages=len(sent),
        cached_tokens=int(cached_tokens or 0),
        reasoning_tokens=int(reasoning_tokens or 0),
    )


@dataclass(frozen=True)
class TextDelta:
    """A piece of streamed text."""

    text: str


@dataclass(frozen=True)
class StreamDone:
    """Final stream event: the whole text plus usage (same shape as a non-streamed call)."""

    result: LLMResult


StreamEvent = TextDelta | StreamDone


@dataclass
class CallOptions:
    temperature: float = 0.2
    max_tokens: int = 900
    json_schema: dict[str, Any] | None = None  # JSON Schema the reply must follow
    # Reasoning effort for models that take one (Groq gpt-oss: "low" | "medium" | "high").
    # None = not sent, so the provider's default applies (OPT_REASONING_EFFORT sets it).
    reasoning_effort: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def estimate_tokens(text: str) -> int:
    """Rough token count (about 4 characters per token) for providers that report no usage."""
    return estimate_tokens_for_chars(len(text))


def estimate_tokens_for_chars(chars: int) -> int:
    return max(1, (chars + 3) // 4) if chars else 0
