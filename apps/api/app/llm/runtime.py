"""Applies the admin's AI provider choices to the running app.

The choices live in app_settings["ai.providers"] as {role: {provider, model}}; a role that is not
there uses the environment. Every request that needs a model calls `sync` first, so a change takes
effect on the next request, also in other worker processes. Only the parts whose role changed are
rebuilt, and requests already running keep the objects they started with.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from starlette.datastructures import State

from app.cache.service import CachedQueryEmbedder, LLMCache
from app.core.config import Settings
from app.core.errors import AppError
from app.db.repositories import AppSettingsRepository
from app.db.session import Database
from app.llm.embeddings import EmbeddingProviderUnavailableError, get_embedding_provider
from app.llm.errors import ProviderUnavailableError
from app.llm.registry import build_judge_router, build_router
from app.llm.selection import ROLES, Choice, current_choices, with_choices

logger = logging.getLogger(__name__)

SETTING_KEY = "ai.providers"
CHAT_ROLES = {"chat_primary", "chat_fallback"}


def stored_choices(value: dict[str, Any] | None) -> dict[str, Choice]:
    """The overrides saved in app_settings (unknown or malformed entries are ignored)."""
    choices: dict[str, Choice] = {}
    for role in ROLES:
        item = (value or {}).get(role)
        if isinstance(item, dict) and item.get("provider"):
            choices[role] = Choice(str(item["provider"]), str(item.get("model") or ""))
    return choices


def build_embedder(settings: Settings, db: Database) -> CachedQueryEmbedder | None:
    try:
        return CachedQueryEmbedder(get_embedding_provider(settings), LLMCache(db))
    except EmbeddingProviderUnavailableError:
        logger.warning("embedding provider unavailable: hybrid fallback and plain_rag degraded")
        return None


class AIRuntime:
    def __init__(self, settings: Settings) -> None:
        self.base = settings  # the environment
        self.effective = settings  # the environment plus the admin's choices
        self.overrides: dict[str, Choice] = {}
        self.retired: list[Any] = []  # replaced providers, closed at shutdown
        self._lock = asyncio.Lock()

    async def sync(self, state: State) -> None:
        """Apply the stored choices if they changed. If the database cannot be read, the current
        providers stay in place (the request itself will report the database problem)."""
        try:
            async with state.db.sessions()() as session:
                value = await AppSettingsRepository(session).get(SETTING_KEY)
        except (SQLAlchemyError, OSError, AppError):
            logger.warning("could not read the AI provider settings", exc_info=True)
            return
        overrides = stored_choices(value)
        if overrides == self.overrides:
            return
        async with self._lock:
            if overrides != self.overrides:
                self.apply(state, overrides)

    def apply(self, state: State, overrides: dict[str, Choice]) -> None:
        try:
            effective = with_choices(self.base, overrides)
        except ValueError:
            logger.error("stored AI provider settings are invalid; using the environment")
            effective = self.base
        before, after = current_choices(self.effective), current_choices(effective)
        changed = {role for role in ROLES if before[role] != after[role]}
        try:
            if changed & CHAT_ROLES:
                router = build_router(effective)
                self.retired += state.llm.providers
                state.llm = router
            if "judge" in changed:
                judge = build_judge_router(effective)
                self.retired += state.judge_llm.providers
                state.judge_llm = judge
        except ProviderUnavailableError:
            logger.error("a stored AI provider is unknown; keeping the previous one", exc_info=True)
        embedder = state.tutor.embedder
        if "embedding" in changed:
            if embedder is not None:
                self.retired.append(embedder)
            embedder = build_embedder(effective, state.db)
        state.tutor = dataclasses.replace(state.tutor, llm=state.llm, embedder=embedder)
        self.effective, self.overrides = effective, overrides
        if changed:
            logger.info(
                "AI providers changed: %s",
                ", ".join(f"{r}={after[r].provider}:{after[r].model}" for r in sorted(changed)),
            )

    async def aclose(self, state: State) -> None:
        live: list[Any] = [*state.llm.providers, *state.judge_llm.providers]
        if state.tutor.embedder is not None:
            live.append(state.tutor.embedder)
        for item in [*self.retired, *live]:
            await item.aclose()
        self.retired.clear()
