"""Admin: choose the provider and model for each AI role at runtime.

The environment gives the defaults; a choice saved here overrides one role until it is reset. Only
providers that are configured and reachable can be chosen, and changes are audit-logged.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import CurrentUser, require_role
from app.content.vectors import vector_spaces
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.profiles import ProfileRepository
from app.db.repositories import AppSettingsRepository
from app.db.session import get_session
from app.llm.catalog import ProviderStatus, probe_providers
from app.llm.embeddings import EmbeddingProviderUnavailableError, get_embedding_provider
from app.llm.errors import LLMError
from app.llm.runtime import SETTING_KEY, stored_choices
from app.llm.selection import NO_PROVIDER, ROLES, Choice, current_choices, with_choices

router = APIRouter(prefix="/admin/ai-providers", tags=["admin"])

AdminUser = Annotated[CurrentUser, Depends(require_role("admin"))]
Session = Annotated[AsyncSession, Depends(get_session)]
AppSettings = Annotated[Settings, Depends(get_settings)]
Role = Literal["chat_primary", "chat_fallback", "judge", "embedding"]

ProbeFn = Callable[[Settings], Awaitable[list[ProviderStatus]]]
EmbedCheckFn = Callable[[Settings], Awaitable[None]]


def get_prober() -> ProbeFn:
    return probe_providers


async def check_embedding(settings: Settings) -> None:
    """One real embedding with the chosen model: it must answer with EMBEDDING_DIM numbers."""
    provider = get_embedding_provider(settings)
    try:
        vector = (await provider.embed_queries(["dimension check"]))[0]
    finally:
        await provider.aclose()
    if len(vector) != settings.embedding_dim:
        raise EmbeddingProviderUnavailableError(
            f"the model returns {len(vector)} dimensions, but the database stores "
            f"{settings.embedding_dim}"
        )


def get_embedding_check() -> EmbedCheckFn:
    return check_embedding


Prober = Annotated[ProbeFn, Depends(get_prober)]
EmbeddingCheck = Annotated[EmbedCheckFn, Depends(get_embedding_check)]


class ModelChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=20)
    model: str = Field(default="", max_length=200)


class ProvidersIn(BaseModel):
    """Only the roles that are sent change. `null` puts a role back to the environment default;
    `{"provider": "none"}` switches the fallback off."""

    model_config = ConfigDict(extra="forbid")

    chat_primary: ModelChoice | None = None
    chat_fallback: ModelChoice | None = None
    judge: ModelChoice | None = None
    embedding: ModelChoice | None = None


class RoleOut(BaseModel):
    role: Role
    provider: str
    model: str
    source: Literal["env", "admin"]
    default_provider: str
    default_model: str


class ProviderOut(BaseModel):
    id: str
    label: str
    local: bool
    configured: bool
    reachable: bool
    reason: str | None
    chat_models: list[str]
    embedding_models: list[str]


class VectorSpaceOut(BaseModel):
    model: str
    current: int
    total: int


class ProvidersOut(BaseModel):
    roles: list[RoleOut]
    providers: list[ProviderOut]
    vector_spaces: list[VectorSpaceOut]
    embedding_dim: int


async def _view(
    session: AsyncSession,
    settings: Settings,
    stored: dict[str, Choice],
    providers: list[ProviderStatus],
) -> ProvidersOut:
    defaults = current_choices(settings)
    try:
        effective = current_choices(with_choices(settings, stored))
    except ValueError:
        effective = defaults
    return ProvidersOut(
        roles=[
            RoleOut(
                role=role,
                provider=effective[role].provider,
                model=effective[role].model,
                source="admin" if role in stored else "env",
                default_provider=defaults[role].provider,
                default_model=defaults[role].model,
            )
            for role in ROLES
        ],
        providers=[ProviderOut.model_validate(p, from_attributes=True) for p in providers],
        vector_spaces=[
            VectorSpaceOut.model_validate(s, from_attributes=True)
            for s in await vector_spaces(session)
        ],
        embedding_dim=settings.embedding_dim,
    )


def _check_choice(role: str, choice: ModelChoice, providers: list[ProviderStatus]) -> None:
    if choice.provider == NO_PROVIDER:
        if role != "chat_fallback":
            raise AppError("validation_error", "Only the fallback can be switched off.", 422)
        return
    found = next((p for p in providers if p.id == choice.provider), None)
    if found is None:
        raise AppError("validation_error", f"Unknown provider '{choice.provider}'.", 422)
    if not found.available:
        raise AppError("provider_unavailable", f"{found.label} cannot be used: {found.reason}", 422)
    models = found.embedding_models if role == "embedding" else found.chat_models
    if choice.model not in models:
        kind = "embedding" if role == "embedding" else "chat"
        raise AppError(
            "validation_error",
            f"{found.label} has no {kind} model called '{choice.model}'.",
            422,
        )


@router.get("")
async def get_providers(
    _: AdminUser, session: Session, settings: AppSettings, probe: Prober
) -> ProvidersOut:
    stored = stored_choices(await AppSettingsRepository(session).get(SETTING_KEY))
    return await _view(session, settings, stored, await probe(settings))


@router.put("")
async def put_providers(
    body: ProvidersIn,
    request: Request,
    admin: AdminUser,
    session: Session,
    settings: AppSettings,
    probe: Prober,
    embedding_check: EmbeddingCheck,
) -> ProvidersOut:
    changes: dict[str, ModelChoice | None] = {
        role: getattr(body, role) for role in ROLES if role in body.model_fields_set
    }
    if not changes:
        raise AppError("validation_error", "Send at least one role.", 422)
    providers = await probe(settings)
    for role, choice in changes.items():
        if choice is not None:
            _check_choice(role, choice, providers)
    embedding = changes.get("embedding")
    if embedding is not None:
        chosen = with_choices(settings, {"embedding": Choice(embedding.provider, embedding.model)})
        try:
            await embedding_check(chosen)
        except (LLMError, EmbeddingProviderUnavailableError) as e:
            raise AppError(
                "provider_unavailable", f"That embedding model cannot be used: {e}", 422
            ) from e

    repo = AppSettingsRepository(session)
    saved: dict[str, dict[str, str]] = dict(await repo.get(SETTING_KEY) or {})
    for role, choice in changes.items():
        if choice is None:
            saved.pop(role, None)
        else:
            saved[role] = choice.model_dump()
    await repo.set(SETTING_KEY, saved)
    await ProfileRepository(session).audit(
        admin.id,
        "ai_providers.update",
        ",".join(sorted(changes)),
        {role: c.model_dump() if c else None for role, c in changes.items()},
    )
    await session.commit()  # saved first, then applied to this process
    stored = stored_choices(saved)
    request.app.state.ai.apply(request.app.state, stored)
    return await _view(session, settings, stored, providers)
