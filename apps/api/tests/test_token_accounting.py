"""F2 token accounting: provider-reported usage beside the 4-chars estimate, per call role, and the
calibrated estimator (fit hand-checked below)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.llm import tokens as tokens_mod
from app.llm.fake import FakeProvider
from app.llm.gemini import GeminiProvider
from app.llm.groq import GroqProvider
from app.llm.ollama import OllamaProvider
from app.llm.router import LLMRouter
from app.llm.tokens import Calibration, Sample, TokenEstimator, estimator_for, fit
from app.llm.types import CallOptions, LLMResult, Message, StreamDone, measured
from app.tutor.gather import fill_budget
from tests.test_llm_providers import MSGS, collect, mock

# ---------------------------------------------------------------- measured()


def test_measured_keeps_reported_counts_and_the_estimate_side_by_side() -> None:
    r = measured(
        text="x" * 40,
        provider="groq",
        model="m",
        sent=["a" * 100, "b" * 21],
        reported_in=50,
        reported_out=12,
        latency_ms=5,
        cached_tokens=32,
        reasoning_tokens=4,
    )
    assert (r.tokens_in, r.tokens_out, r.usage_reported) == (50, 12, True)
    # 121 chars -> ceil(121/4) = 31; 40 chars -> 10
    assert (r.est_tokens_in, r.est_tokens_out) == (31, 10)
    assert (r.prompt_chars, r.completion_chars, r.prompt_messages) == (121, 40, 2)
    assert (r.cached_tokens, r.reasoning_tokens) == (32, 4)


def test_measured_without_usage_falls_back_to_the_estimate_and_says_so() -> None:
    r = measured(
        text="abcd" * 3, provider="x", model="m", sent=["abcdefgh"], reported_in=None,
        reported_out=None, latency_ms=0,
    )  # fmt: skip
    assert (r.tokens_in, r.tokens_out, r.usage_reported) == (2, 3, False)
    assert (r.est_tokens_in, r.est_tokens_out) == (2, 3)


def test_merged_repair_call_adds_both_calls_usage() -> None:
    a = LLMResult("bad", "p", "m", 10, 2, 5, usage_reported=True, est_tokens_in=9, prompt_chars=36,
                  cached_tokens=4)  # fmt: skip
    b = LLMResult("ok", "p", "m", 20, 3, 7, usage_reported=True, est_tokens_in=18, prompt_chars=72)
    m = a.merged(b)
    assert (m.text, m.tokens_in, m.tokens_out, m.latency_ms) == ("ok", 30, 5, 12)
    assert (m.est_tokens_in, m.prompt_chars, m.cached_tokens, m.usage_reported) == (
        27,
        108,
        4,
        True,
    )
    assert not a.merged(b.with_(usage_reported=False)).usage_reported


# ---------------------------------------------------------------- providers


async def test_groq_reports_cached_and_reasoning_tokens() -> None:
    body = {
        "choices": [{"message": {"content": "A heap."}}],
        "usage": {
            "prompt_tokens": 400, "completion_tokens": 60,
            "prompt_tokens_details": {"cached_tokens": 384},
            "completion_tokens_details": {"reasoning_tokens": 52},
        },
    }  # fmt: skip
    client, _ = mock(lambda r: httpx.Response(200, json=body))
    p = GroqProvider("g", "k", "https://groq.test/openai/v1", client=client)
    res = await p.complete(MSGS, CallOptions())
    assert (res.tokens_in, res.tokens_out, res.cached_tokens, res.reasoning_tokens) == (
        400, 60, 384, 52,
    )  # fmt: skip
    assert res.usage_reported and res.est_tokens_in == (sum(len(m.content) for m in MSGS) + 3) // 4


async def test_groq_estimate_counts_the_json_schema_instruction_it_adds() -> None:
    client, _ = mock(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})
    )
    p = GroqProvider("g", "k", "https://groq.test/openai/v1", client=client)
    res = await p.complete(MSGS, CallOptions(json_schema={"type": "object", "title": "Pick"}))
    plain = sum(len(m.content) for m in MSGS)
    assert res.prompt_chars > plain and res.prompt_messages == len(MSGS) + 1
    assert not res.usage_reported and res.tokens_in == res.est_tokens_in


async def test_groq_stream_reports_usage_from_the_last_chunk() -> None:
    chunks = [
        {"choices": [{"delta": {"content": "Hi"}}]},
        {"choices": [], "usage": {"prompt_tokens": 30, "completion_tokens": 5,
                                  "prompt_tokens_details": {"cached_tokens": 0}}},
    ]  # fmt: skip
    sse = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    client, _ = mock(lambda r: httpx.Response(200, text=sse))
    p = GroqProvider("g", "k", "https://groq.test/openai/v1", client=client)
    _, done = await collect(p.stream(MSGS, CallOptions()))
    assert done.result.usage_reported and (done.result.tokens_in, done.result.tokens_out) == (30, 5)


async def test_gemini_output_includes_thinking_tokens() -> None:
    body = {
        "candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]}}],
        "usageMetadata": {"promptTokenCount": 90, "candidatesTokenCount": 7,
                          "thoughtsTokenCount": 33, "cachedContentTokenCount": 64},
    }  # fmt: skip
    client, _ = mock(lambda r: httpx.Response(200, json=body))
    res = await GeminiProvider("gm", "k", http_client=client).complete(MSGS, CallOptions())
    assert (res.tokens_in, res.tokens_out, res.reasoning_tokens, res.cached_tokens) == (
        90,
        40,
        33,
        64,
    )
    assert res.usage_reported


async def test_ollama_reads_prompt_eval_and_eval_counts() -> None:
    def handler(r: httpx.Request) -> httpx.Response:
        if r.url.path == "/api/show":
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"message": {"content": "ok"}, "done": True,
                                          "prompt_eval_count": 77, "eval_count": 9})  # fmt: skip

    client, _ = mock(handler)
    res = await OllamaProvider("q", client=client).complete(MSGS, CallOptions())
    assert (res.tokens_in, res.tokens_out, res.usage_reported) == (77, 9, True)


async def test_fake_provider_never_claims_reported_usage() -> None:
    res = await FakeProvider().complete(MSGS, CallOptions())
    assert not res.usage_reported and res.tokens_in == res.est_tokens_in > 0


async def test_router_stream_keeps_accounting_fields() -> None:
    router = LLMRouter([FakeProvider(script=["hello there"])])
    done = None
    async for ev in router.stream([Message("user", "hi")]):
        if isinstance(ev, StreamDone):
            done = ev.result
    assert done is not None and done.prompt_chars == 2 and done.est_tokens_out == 3


# ---------------------------------------------------------------- calibration


def test_fit_recovers_ratio_and_message_overhead() -> None:
    # tokens = chars / 3.5 + 4 per message, exactly
    samples = [Sample(chars=c, messages=m, tokens=round(c / 3.5 + 4 * m))
               for c, m in [(3500, 2), (7000, 3), (10500, 2), (1400, 1), (14000, 4)]]  # fmt: skip
    cal = fit(samples, fitted_on="run-x")
    assert cal.chars_per_token == pytest.approx(3.5, rel=1e-3)
    assert cal.tokens_per_message == pytest.approx(4.0, abs=0.05)
    assert cal.n == 5 and cal.fitted_on == "run-x"
    assert cal.mape_fitted is not None and cal.mape_chars4 is not None
    assert cal.mape_fitted < 0.01 < cal.mape_chars4  # the fitted rule is the better one here


def test_fit_rejects_too_few_samples() -> None:
    with pytest.raises(ValueError):
        fit([Sample(100, 1, 25)])


def test_estimator_default_is_the_four_chars_rule() -> None:
    est = TokenEstimator()
    assert (est.tokens(""), est.tokens("abc"), est.tokens("a" * 401)) == (0, 1, 101)
    assert est.chars_for(10) == 40 and not est.calibrated


def test_estimator_for_uses_the_calibration_file_only_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "cal.json"
    tokens_mod.save_calibrations({"groq:m": Calibration(chars_per_token=2.0, n=10)}, path)
    monkeypatch.setattr(tokens_mod, "CALIBRATION_FILE", path)
    assert estimator_for("groq", "m", "chars4").chars_per_token == 4.0
    assert estimator_for("groq", "m", "calibrated").chars_per_token == 2.0
    assert estimator_for("groq", "other", "calibrated").chars_per_token == 4.0  # not calibrated


def test_budget_follows_the_estimator() -> None:
    from app.graph.repository import ChunkRecord

    chunk = ChunkRecord(id="c1", concept_id="x", subject_id="dsa", kind="overview", heading="H", text="y" * 398,
                        order=0)  # fmt: skip
    # body = "H\n" + 398 chars = 400 chars: 100 tokens at 4 chars/token, 200 at 2 chars/token
    assert fill_budget([(chunk, None)], 150).used_tokens == 100
    two = TokenEstimator(Calibration(chars_per_token=2.0, n=1))
    assert fill_budget([(chunk, None)], 150, two).used_tokens == 0  # does not fit; too short to cut


# ---------------------------------------------------------------- reasoning effort (F2 flag g)


async def test_groq_sends_reasoning_effort_only_when_set_and_keeps_response_meta() -> None:
    body = {
        "id": "chatcmpl-1",
        "service_tier": "on_demand",
        "x_groq": {"id": "req_1"},
        "choices": [{"message": {"content": "{}", "reasoning": "think think"}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    client, seen = mock(lambda r: httpx.Response(200, json=body))
    p = GroqProvider("g", "k", "https://groq.test/openai/v1", client=client)
    default = await p.complete(MSGS, CallOptions())
    await p.complete(MSGS, CallOptions(reasoning_effort="low"))
    sent = [json.loads(r.content) for r in seen]
    assert "reasoning_effort" not in sent[0]  # provider default: not sent at all
    assert sent[1]["reasoning_effort"] == "low"
    meta = default.provider_meta
    assert meta["service_tier"] == "on_demand" and meta["x_groq"] == {"id": "req_1"}
    assert meta["reasoning_chars"] == len("think think") and "choices" not in meta
    assert "reasoning" in meta["message_fields"] and "think" not in json.dumps(meta)


async def test_router_passes_reasoning_effort_to_the_provider() -> None:
    seen: list[CallOptions] = []

    class Recorder(FakeProvider):
        async def complete(self, messages, options):  # type: ignore[no-untyped-def]
            seen.append(options)
            return await super().complete(messages, options)

    router = LLMRouter([Recorder()])
    await router.complete(MSGS, reasoning_effort="low")
    await router.complete(MSGS)
    assert [o.reasoning_effort for o in seen] == ["low", None]
