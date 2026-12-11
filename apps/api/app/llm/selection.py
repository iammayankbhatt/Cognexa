"""Which provider and model each AI role uses.

The environment gives the defaults. Two things may override them, both through `with_choices`:
the admin page (stored in app_settings["ai.providers"], app/llm/runtime.py) and the command line of
the evaluation and seeding scripts. Students cannot choose providers.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.core.config import Settings
from app.llm.embeddings import FAKE_EMBEDDING_MODEL, ollama_embedding_model
from app.llm.registry import chat_model

ROLES = ("chat_primary", "chat_fallback", "judge", "embedding")
NO_PROVIDER = "none"  # only the fallback may be switched off

_FIELDS = {
    "chat_primary": ("llm_primary_provider", "llm_primary_model"),
    "chat_fallback": ("llm_fallback_provider", "llm_fallback_model"),
    "judge": ("llm_judge_provider", "llm_judge_model"),
    "embedding": ("embedding_provider", "embedding_model"),
}


@dataclass(frozen=True)
class Choice:
    provider: str
    model: str = ""


def current_choices(settings: Settings) -> dict[str, Choice]:
    """What `settings` resolve to, with Ollama's default model names filled in."""
    choices: dict[str, Choice] = {}
    for role, (provider_field, model_field) in _FIELDS.items():
        provider = getattr(settings, provider_field)
        model = getattr(settings, model_field)
        if not provider:
            choices[role] = Choice(NO_PROVIDER)
            continue
        if role == "embedding":
            resolved = ollama_embedding_model(settings) if provider == "ollama" else model
        else:
            resolved = chat_model(provider, model, settings)
        if provider == "ollama":
            resolved = resolved.removesuffix(":latest")
        if role == "chat_fallback" and not resolved:
            choices[role] = Choice(NO_PROVIDER)
        else:
            choices[role] = Choice(provider, resolved)
    return choices


def default_model(role: str, provider: str, settings: Settings) -> str | None:
    """The model to use when only a provider was named. None = there is no safe default."""
    embedding = role == "embedding"
    if provider == "ollama":
        return (settings.ollama_embed_model if embedding else settings.ollama_chat_model) or None
    if provider == "fake":
        return FAKE_EMBEDDING_MODEL if embedding else "fake-model"
    current = current_choices(settings)
    # the role's own env model first, then another chat role that uses the same provider
    others = [] if embedding else ["chat_primary", "chat_fallback", "judge"]
    for candidate in [role, *others]:
        choice = current[candidate]
        if choice.provider == provider and choice.model:
            return choice.model
    return None


def with_choices(settings: Settings, choices: Mapping[str, Choice]) -> Settings:
    """A copy of `settings` with the given roles replaced. Raises ValueError when a model is
    needed and there is no default for it."""
    update: dict[str, str | None] = {}
    for role, choice in choices.items():
        provider_field, model_field = _FIELDS[role]
        if choice.provider == NO_PROVIDER:
            if role != "chat_fallback":
                raise ValueError(f"{role} needs a provider")
            update[provider_field] = update[model_field] = None
            continue
        model = choice.model or default_model(role, choice.provider, settings)
        if not model:
            raise ValueError(f"name a model for {role}: there is no default for {choice.provider}")
        update[provider_field] = choice.provider
        update[model_field] = model
    return settings.model_copy(update=update)
