"""Builds providers and routers from settings. Model ids come only from env (CLAUDE.md §3)."""

from __future__ import annotations

from app.core.config import Settings
from app.llm.base import LLMProvider
from app.llm.errors import ProviderUnavailableError
from app.llm.fake import FakeProvider
from app.llm.router import LLMRouter

PROVIDER_IDS = ("fake", "groq", "gemini", "ollama")
_PLACEHOLDER_MODEL = "fake-model"


def chat_model(provider_id: str, model: str | None, settings: Settings) -> str:
    """The model id for a role. For Ollama a blank (or still-default) LLM_*_MODEL means
    OLLAMA_CHAT_MODEL, so switching a role to Ollama needs only the provider variable."""
    if provider_id == "ollama" and model in (None, "", _PLACEHOLDER_MODEL):
        return settings.ollama_chat_model or ""
    return model or ""


def build_provider(provider_id: str, model: str, settings: Settings) -> LLMProvider:
    """Construct a provider. A missing API key does not fail here: the provider raises
    ProviderUnavailableError when called, so the router can fall back and the app still starts."""
    if provider_id == "fake":
        return FakeProvider(model=model)
    if provider_id == "groq":
        from app.llm.groq import GroqProvider

        return GroqProvider(
            model, settings.groq_api_key, settings.groq_base_url, settings.llm_timeout_s
        )
    if provider_id == "gemini":
        from app.llm.gemini import GeminiProvider

        return GeminiProvider(
            model,
            settings.gemini_api_key,
            settings.llm_timeout_s,
            api_version=settings.gemini_api_version,
            thinking_level=settings.gemini_thinking_level,
        )
    if provider_id == "ollama":
        from app.llm.ollama import OllamaProvider

        return OllamaProvider(
            chat_model(provider_id, model, settings),
            settings.ollama_base_url,
            settings.ollama_timeout_s,
            settings.ollama_num_ctx,
            settings.ollama_keep_alive,
            settings.ollama_thinking_budget,
        )
    raise ProviderUnavailableError(
        f"unknown LLM provider '{provider_id}' (expected one of {', '.join(PROVIDER_IDS)})"
    )


def _router(providers: list[LLMProvider], settings: Settings) -> LLMRouter:
    return LLMRouter(
        providers,
        max_attempts=settings.llm_max_attempts,
        backoff_base_s=settings.llm_backoff_base_s,
        backoff_max_s=settings.llm_backoff_max_s,
        breaker_threshold=settings.llm_breaker_threshold,
        breaker_cooldown_s=settings.llm_breaker_cooldown_s,
    )


def router_for(providers: list[LLMProvider], settings: Settings) -> LLMRouter:
    """A router over the given providers with the configured retry and breaker settings (used by
    the evaluation scripts to route through wrapped providers, e.g. evaluation/replay.py)."""
    return _router(providers, settings)


def build_router(settings: Settings) -> LLMRouter:
    """Primary + fallback router used by the tutor and the classifier."""
    providers = [
        build_provider(settings.llm_primary_provider, settings.llm_primary_model, settings)
    ]
    fb_id = settings.llm_fallback_provider
    if fb_id:
        fb_model = chat_model(fb_id, settings.llm_fallback_model, settings)
        primary = (providers[0].name, providers[0].model)
        if fb_model:
            fallback = build_provider(fb_id, fb_model, settings)
            if (fallback.name, fallback.model) != primary:
                providers.append(fallback)
    return _router(providers, settings)


def build_judge_router(settings: Settings) -> LLMRouter:
    """Single-provider router for grading / evaluation (LLM_JUDGE_*)."""
    return _router(
        [build_provider(settings.llm_judge_provider, settings.llm_judge_model, settings)], settings
    )
