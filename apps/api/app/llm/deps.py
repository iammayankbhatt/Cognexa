"""FastAPI dependencies for the LLM layer and the usage guard (one instance per app).

Everything that hands out a model first applies the admin's provider choices (app/llm/runtime.py).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Request

from app.llm.embeddings import EmbeddingProvider
from app.llm.router import LLMRouter
from app.usage.guard import UsageGuard

if TYPE_CHECKING:
    from app.tutor.service import TutorDeps


async def _sync(request: Request) -> None:
    await request.app.state.ai.sync(request.app.state)


async def get_llm(request: Request) -> LLMRouter:
    await _sync(request)
    router: LLMRouter = request.app.state.llm
    return router


async def get_judge_llm(request: Request) -> LLMRouter:
    await _sync(request)
    router: LLMRouter = request.app.state.judge_llm
    return router


async def get_tutor_deps(request: Request) -> TutorDeps:
    await _sync(request)
    deps: TutorDeps = request.app.state.tutor
    return deps


async def get_embedder(request: Request) -> EmbeddingProvider | None:
    return (await get_tutor_deps(request)).embedder


def get_usage_guard(request: Request) -> UsageGuard:
    guard: UsageGuard = request.app.state.usage_guard
    return guard
