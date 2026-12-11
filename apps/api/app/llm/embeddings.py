"""Embedding providers (part of the LLM provider layer, CLAUDE.md rule 1).

FakeEmbeddingProvider (deterministic, offline) is the default so content can be embedded and plain
RAG works locally without keys. The real providers are GeminiEmbeddingProvider (app/llm/gemini.py)
and OllamaEmbeddingProvider (app/llm/ollama.py). Every model has its own vector space in the
database: vectors from different models are never compared.
"""

from __future__ import annotations

import hashlib
import math
import re
from abc import ABC, abstractmethod

from app.core.config import Settings

_TOKEN = re.compile(r"[a-z0-9_]+")

EMBEDDING_PROVIDER_IDS = ("fake", "gemini", "ollama")
FAKE_EMBEDDING_MODEL = "fake-embedding"


class EmbeddingProviderUnavailableError(RuntimeError):
    pass


class EmbeddingProvider(ABC):
    """Turns texts into fixed-size vectors."""

    name: str = "custom"  # provider id
    model: str
    dim: int

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one vector of length `dim` per input text (documents to be searched), in order."""

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        """Vectors for search queries. Providers that treat queries differently override this."""
        return await self.embed(texts)

    async def aclose(self) -> None:  # noqa: B027 - optional hook, default no-op
        """Release network resources."""


class FakeEmbeddingProvider(EmbeddingProvider):
    """Deterministic hashed bag-of-words vectors, L2-normalised.

    Texts that share words get a high cosine similarity, so retrieval over fake embeddings behaves
    sensibly in local development and tests. Not semantic: it knows nothing about synonyms.
    """

    name = "fake"

    def __init__(self, dim: int = 768, model: str = FAKE_EMBEDDING_MODEL) -> None:
        if dim < 8:
            raise ValueError("dim must be at least 8")
        self.dim = dim
        self.model = model

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for token in _TOKEN.findall(text.lower()):
            digest = hashlib.sha256(token.encode()).digest()
            idx = int.from_bytes(digest[:4], "big") % self.dim
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            vec[0] = 1.0  # empty / symbol-only text still gets a valid unit vector
            return vec
        return [v / norm for v in vec]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]


def ollama_embedding_model(settings: Settings) -> str:
    """EMBEDDING_MODEL when it names a model, else OLLAMA_EMBED_MODEL."""
    if settings.embedding_model not in ("", FAKE_EMBEDDING_MODEL):
        return settings.embedding_model
    return settings.ollama_embed_model or ""


def get_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """EMBEDDING_PROVIDER = fake (default, offline), gemini (needs GEMINI_API_KEY) or ollama."""
    if settings.embedding_provider == "fake":
        return FakeEmbeddingProvider(settings.embedding_dim, settings.embedding_model)
    if settings.embedding_provider == "gemini":
        if not settings.gemini_api_key:
            raise EmbeddingProviderUnavailableError(
                "EMBEDDING_PROVIDER=gemini needs GEMINI_API_KEY (or use EMBEDDING_PROVIDER=fake)"
            )
        from app.llm.gemini import GeminiEmbeddingProvider  # local import: avoids a cycle

        return GeminiEmbeddingProvider(
            settings.embedding_model,
            settings.embedding_dim,
            settings.gemini_api_key,
            settings.llm_timeout_s,
            api_version=settings.gemini_api_version,
        )
    if settings.embedding_provider == "ollama":
        model = ollama_embedding_model(settings)
        if not model:
            raise EmbeddingProviderUnavailableError(
                "EMBEDDING_PROVIDER=ollama needs OLLAMA_EMBED_MODEL"
            )
        from app.llm.ollama import OllamaEmbeddingProvider  # local import: avoids a cycle

        return OllamaEmbeddingProvider(
            model,
            settings.embedding_dim,
            settings.ollama_base_url,
            settings.ollama_timeout_s,
            settings.ollama_keep_alive,
            settings.ollama_embed_doc_prefix,
            settings.ollama_embed_query_prefix,
        )
    raise EmbeddingProviderUnavailableError(
        f"unknown embedding provider '{settings.embedding_provider}' "
        f"(use one of {', '.join(EMBEDDING_PROVIDER_IDS)})"
    )
