"""Choosing providers: selection rules, which providers can be offered (mocked HTTP), and the
evaluation harness's command-line overrides. No database."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.llm.catalog import ProviderStatus, probe_providers
from app.llm.runtime import stored_choices
from app.llm.selection import Choice, current_choices, default_model, with_choices

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


def settings(**kw: Any) -> Settings:
    return Settings(_env_file=None, **kw)


def env_settings(**kw: Any) -> Settings:
    values: dict[str, Any] = {
        "llm_primary_provider": "groq",
        "llm_primary_model": "big-model",
        "llm_fallback_provider": "gemini",
        "llm_fallback_model": "flash-model",
        "llm_judge_provider": "groq",
        "llm_judge_model": "judge-model",
        "embedding_provider": "gemini",
        "embedding_model": "embed-model",
        "ollama_chat_model": "local-chat",
        "ollama_embed_model": "local-embed:latest",
    }
    return settings(**{**values, **kw})


# ------------------------------------------------------------------ selection
def test_current_choices_reads_every_role_from_the_environment() -> None:
    assert current_choices(env_settings()) == {
        "chat_primary": Choice("groq", "big-model"),
        "chat_fallback": Choice("gemini", "flash-model"),
        "judge": Choice("groq", "judge-model"),
        "embedding": Choice("gemini", "embed-model"),
    }


def test_ollama_roles_take_their_model_from_the_ollama_variables() -> None:
    s = env_settings(
        llm_primary_provider="ollama",
        llm_primary_model="fake-model",
        embedding_provider="ollama",
        embedding_model="",
    )
    choices = current_choices(s)
    assert choices["chat_primary"] == Choice("ollama", "local-chat")
    assert choices["embedding"] == Choice("ollama", "local-embed")  # ":latest" is dropped


def test_with_choices_changes_only_the_named_roles() -> None:
    base = env_settings()
    changed = with_choices(
        base, {"chat_primary": Choice("ollama"), "chat_fallback": Choice("none")}
    )
    assert current_choices(changed)["chat_primary"] == Choice("ollama", "local-chat")
    assert current_choices(changed)["chat_fallback"] == Choice("none")
    assert current_choices(changed)["judge"] == current_choices(base)["judge"]
    assert base.llm_primary_provider == "groq"  # a copy, the environment is untouched


def test_a_provider_without_a_model_needs_a_safe_default() -> None:
    base = env_settings()
    assert default_model("judge", "gemini", base) == "flash-model"  # another chat role uses it
    with pytest.raises(ValueError, match="name a model"):
        with_choices(env_settings(ollama_chat_model=None), {"chat_primary": Choice("ollama")})
    with pytest.raises(ValueError, match="needs a provider"):
        with_choices(base, {"judge": Choice("none")})


def test_stored_choices_ignores_anything_malformed() -> None:
    assert stored_choices(None) == {}
    value = {
        "chat_primary": {"provider": "ollama", "model": "m"},
        "judge": "groq",
        "embedding": {"model": "no provider"},
        "student": {"provider": "groq"},
    }
    assert stored_choices(value) == {"chat_primary": Choice("ollama", "m")}


# ------------------------------------------------------------------ which providers can be offered
def by_id(found: list[ProviderStatus]) -> dict[str, ProviderStatus]:
    return {p.id: p for p in found}


async def probe(s: Settings, handler: Any) -> dict[str, ProviderStatus]:
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        return by_id(await probe_providers(s, client))


async def test_probe_lists_models_of_reachable_providers() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            assert request.headers["authorization"] == "Bearer k"
            return httpx.Response(200, json={"data": [{"id": "b"}, {"id": "a"}]})
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "local-chat:4b", "capabilities": ["completion"]},
                        {"name": "local-embed:latest", "capabilities": ["embedding"]},
                    ]
                },
            )
        return httpx.Response(200, json={"version": "0.0.0"})

    found = await probe(settings(groq_api_key="k", gemini_api_key=None), handler)
    assert found["groq"].available and found["groq"].chat_models == ["a", "b"]
    assert found["ollama"].available and found["ollama"].local
    assert found["ollama"].chat_models == ["local-chat:4b"]
    assert found["ollama"].embedding_models == ["local-embed"]
    assert not found["gemini"].available
    assert found["gemini"].reason == "GEMINI_API_KEY is not set."
    assert "fake" in found


async def test_probe_gives_a_reason_for_each_unusable_provider() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(401, json={})
        raise httpx.ConnectError("refused", request=request)

    found = await probe(settings(groq_api_key="bad", gemini_api_key=None), handler)
    assert found["groq"].reason == "Groq refused the request (HTTP 401)."
    reason = found["ollama"].reason
    assert not found["ollama"].available and reason and "OLLAMA_BASE_URL" in reason


async def test_in_production_a_local_ollama_is_explained_and_fake_is_not_offered() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    found = await probe(
        settings(app_env="production", groq_api_key=None, gemini_api_key=None), handler
    )
    assert "your own computer, which this server cannot reach" in str(found["ollama"].reason)
    assert "fake" not in found


# ------------------------------------------------------------------ evaluation harness overrides
def test_evaluation_flags_override_providers_for_one_run() -> None:
    from evaluation.ragas_eval import build_parser, override_providers

    base = env_settings()
    untouched = override_providers(base, build_parser().parse_args([]))
    assert current_choices(untouched) == current_choices(base)

    args = build_parser().parse_args(
        ["--provider", "ollama", "--judge-provider", "gemini", "--judge-model", "judge-2"]
    )
    run = current_choices(override_providers(base, args))
    assert run["chat_primary"] == Choice("ollama", "local-chat")
    assert run["chat_fallback"] == Choice("none")  # a named generator is never silently replaced
    assert run["judge"] == Choice("gemini", "judge-2")
    assert run["embedding"] == current_choices(base)["embedding"]
