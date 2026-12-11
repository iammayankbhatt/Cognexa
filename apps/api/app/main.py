import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware

from app.api import (
    admin_ai,
    admin_console,
    admin_content,
    admin_eval,
    admin_graph,
    admin_proposals,
    admin_providers,
    admin_users,
    concepts,
    dashboard,
    graph,
    health,
    learn,
    me,
    notes,
    quiz,
    recommendations,
    revision_sheets,
    study,
    tutor,
)
from app.auth.deps import ProfileCache
from app.auth.jwks import JwksCache
from app.cache.service import LLMCache
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestIdMiddleware, UnhandledErrorMiddleware
from app.core.prod_check import production_problems
from app.db.session import Database
from app.graph.provider import GraphProvider
from app.llm.registry import build_judge_router, build_router
from app.llm.runtime import AIRuntime, build_embedder
from app.tutor.catalogue import CatalogueCache
from app.tutor.service import TutorDeps
from app.usage.guard import UsageGuard

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    for problem in production_problems(settings):
        logger.warning("production config: %s", problem)
    db = Database(settings)
    graph_provider = GraphProvider(settings)
    ai = AIRuntime(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await db.dispose()
        await graph_provider.close()
        await ai.aclose(app.state)

    app = FastAPI(title="Cognexa API", version="0.1.0", lifespan=lifespan)
    app.dependency_overrides[get_settings] = lambda: settings
    app.state.db = db
    app.state.graph = graph_provider
    app.state.graph_cache = {}
    jwks_url = settings.effective_jwks_url
    app.state.jwks = JwksCache(jwks_url, ttl_s=settings.jwks_cache_ttl_s) if jwks_url else None
    app.state.profile_cache = ProfileCache(settings.profile_cache_ttl_s)
    app.state.ai = ai
    app.state.llm = build_router(settings)
    app.state.judge_llm = build_judge_router(settings)
    app.state.usage_guard = UsageGuard(db)
    app.state.tutor = TutorDeps(
        llm=app.state.llm,
        embedder=build_embedder(settings, db),
        catalogues=CatalogueCache(),
        cache=LLMCache(db),
    )
    register_error_handlers(app)

    # Added first => innermost: uncaught exceptions become the 500 envelope inside CORS and the
    # request ID (BUG-055).
    app.add_middleware(UnhandledErrorMiddleware)
    # Compress JSON over ~1 KB (graph, dashboard, history). Starlette skips text/event-stream,
    # so tutor answers still stream token by token.
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    # Added last => outermost, so the request ID is set for CORS preflights and errors too.
    app.add_middleware(RequestIdMiddleware)

    app.include_router(health.router)
    app.include_router(me.router)
    app.include_router(concepts.router)
    app.include_router(graph.router)
    app.include_router(admin_users.router)
    app.include_router(admin_ai.router)
    app.include_router(admin_providers.router)
    app.include_router(admin_eval.router)
    app.include_router(admin_graph.router)
    app.include_router(admin_content.router)
    app.include_router(admin_console.router)
    app.include_router(admin_proposals.router)
    app.include_router(tutor.router)
    app.include_router(quiz.router)
    app.include_router(learn.router)
    app.include_router(notes.router)
    app.include_router(recommendations.router)
    app.include_router(dashboard.router)
    app.include_router(revision_sheets.router)
    app.include_router(study.router)
    return app


app = create_app()
