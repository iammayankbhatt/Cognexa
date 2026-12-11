"""Which providers an admin can choose right now, and which models each one offers.

"Configured" means the environment has what the provider needs; "reachable" means a free
model-listing call just succeeded. No tokens are spent.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx

from app.core.config import Settings
from app.llm.embeddings import FAKE_EMBEDDING_MODEL
from app.llm.ollama import PROBE_TIMEOUT_S, ollama_health

logger = logging.getLogger(__name__)

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


@dataclass(frozen=True)
class ProviderStatus:
    id: str
    label: str
    local: bool = False
    configured: bool = True
    reachable: bool = True
    reason: str | None = None  # why it cannot be chosen
    chat_models: list[str] = field(default_factory=list)
    embedding_models: list[str] = field(default_factory=list)

    @property
    def available(self) -> bool:
        return self.configured and self.reachable


def _unavailable(
    pid: str, label: str, reason: str, *, configured: bool = True, local: bool = False
) -> ProviderStatus:
    return ProviderStatus(
        pid, label, local=local, configured=configured, reachable=False, reason=reason
    )


async def _groq(settings: Settings, client: httpx.AsyncClient) -> ProviderStatus:
    if not settings.groq_api_key:
        return _unavailable("groq", "Groq", "GROQ_API_KEY is not set.", configured=False)
    try:
        response = await client.get(
            settings.groq_base_url.rstrip("/") + "/models",
            headers={"Authorization": f"Bearer {settings.groq_api_key}"},
        )
        if response.status_code >= 400:
            return _unavailable(
                "groq", "Groq", f"Groq refused the request (HTTP {response.status_code})."
            )
        models = sorted(str(m["id"]) for m in response.json()["data"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return _unavailable("groq", "Groq", "Groq is not reachable.")
    return ProviderStatus("groq", "Groq", chat_models=models)


async def _gemini(settings: Settings) -> ProviderStatus:
    label = "Google Gemini"
    if not settings.gemini_api_key:
        return _unavailable("gemini", label, "GEMINI_API_KEY is not set.", configured=False)
    from app.llm.gemini import make_client

    chat: list[str] = []
    embedding: list[str] = []
    try:
        client = make_client(
            settings.gemini_api_key, PROBE_TIMEOUT_S, api_version=settings.gemini_api_version
        )
        async for model in await client.aio.models.list():
            name = str(model.name or "").removeprefix("models/")
            actions = model.supported_actions or []
            if name and "generateContent" in actions:
                chat.append(name)
            if name and "embedContent" in actions:
                embedding.append(name)
    except Exception:  # the SDK raises many types; any of them means "cannot be used now"
        logger.warning("could not list Gemini models", exc_info=True)
        return _unavailable("gemini", label, "Gemini is not reachable or the key was refused.")
    return ProviderStatus(
        "gemini", label, chat_models=sorted(chat), embedding_models=sorted(embedding)
    )


async def _ollama(settings: Settings, client: httpx.AsyncClient) -> ProviderStatus:
    label = "Ollama (local)"
    health = await ollama_health(settings.ollama_base_url, client)
    if not health.reachable:
        host = urlparse(settings.ollama_base_url).hostname or ""
        if settings.app_env == "production" and host in _LOCAL_HOSTS:
            reason = (
                "Ollama runs on your own computer, which this server cannot reach. It works when "
                "the API runs on the same machine as Ollama."
            )
        else:
            reason = f"{health.reason} Start the Ollama app, or check OLLAMA_BASE_URL."
        return _unavailable("ollama", label, reason, local=True)
    if not health.models:
        reason = "No models are pulled yet. Run: ollama pull <model>"
        return _unavailable("ollama", label, reason, local=True)
    return ProviderStatus(
        "ollama",
        label,
        local=True,
        chat_models=sorted(m.name for m in health.models if m.chat),
        embedding_models=sorted(m.name for m in health.models if m.embedding),
    )


async def probe_providers(
    settings: Settings, client: httpx.AsyncClient | None = None
) -> list[ProviderStatus]:
    http = client or httpx.AsyncClient(timeout=PROBE_TIMEOUT_S)
    try:
        found = list(
            await asyncio.gather(_groq(settings, http), _gemini(settings), _ollama(settings, http))
        )
    finally:
        if client is None:
            await http.aclose()
    if settings.app_env != "production":
        found.append(
            ProviderStatus(
                "fake",
                "Offline fake (testing)",
                local=False,
                chat_models=["fake-model"],
                embedding_models=[FAKE_EMBEDDING_MODEL],
            )
        )
    return found
