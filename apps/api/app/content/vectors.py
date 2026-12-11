"""Embed content chunks into the vector space of one embedding model (table chunk_embeddings):
batched, retrying, resumable, skipping chunks whose text is unchanged.

A vector is current when its content_hash equals the chunk's. Every model has its own rows, so
switching models never mixes vector spaces and never discards the other model's work.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy import ColumnElement, and_, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.tables import EMBEDDING_DIM, chunk_embeddings, concepts, content_chunks
from app.llm.embeddings import EmbeddingProvider
from app.llm.errors import FatalLLMError

BATCH_SIZE = 32
MAX_ATTEMPTS = 4


class DimensionMismatchError(RuntimeError):
    pass


@dataclass
class EmbedResult:
    embedded: int
    skipped_unchanged: int
    batches: int


def is_current() -> ColumnElement[bool]:
    """SQL condition: the stored vector was computed from the chunk's present text."""
    return chunk_embeddings.c.content_hash.is_not_distinct_from(content_chunks.c.content_hash)


async def store_embedding(
    session: AsyncSession,
    chunk_id: str,
    model: str,
    vector: list[float],
    content_hash: str | None,
) -> None:
    """Insert or replace one chunk's vector in `model`'s space."""
    stmt = insert(chunk_embeddings).values(
        chunk_id=chunk_id, embedding_model=model, embedding=vector, content_hash=content_hash
    )
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=[chunk_embeddings.c.chunk_id, chunk_embeddings.c.embedding_model],
            set_={
                "embedding": stmt.excluded.embedding,
                "content_hash": stmt.excluded.content_hash,
                "updated_at": func.now(),
            },
        )
    )


async def embedded_ids(session: AsyncSession, model: str, chunk_ids: list[str]) -> set[str]:
    """Which of these chunks have a current vector in `model`'s space."""
    if not chunk_ids:
        return set()
    rows = await session.execute(
        select(content_chunks.c.id)
        .join(
            chunk_embeddings,
            and_(
                chunk_embeddings.c.chunk_id == content_chunks.c.id,
                chunk_embeddings.c.embedding_model == model,
                is_current(),
            ),
        )
        .where(content_chunks.c.id.in_(chunk_ids))
    )
    return set(rows.scalars())


@dataclass(frozen=True)
class VectorSpace:
    model: str
    current: int  # chunks with an up-to-date vector
    total: int  # chunks that exist


async def vector_spaces(session: AsyncSession) -> list[VectorSpace]:
    """How complete each embedding model's space is."""
    total = (await session.execute(select(func.count()).select_from(content_chunks))).scalar_one()
    rows = await session.execute(
        select(chunk_embeddings.c.embedding_model, func.count().filter(is_current()))
        .join(content_chunks, content_chunks.c.id == chunk_embeddings.c.chunk_id)
        .group_by(chunk_embeddings.c.embedding_model)
        .order_by(chunk_embeddings.c.embedding_model)
    )
    return [VectorSpace(model, int(current), int(total)) for model, current in rows]


async def database_vector_dim(session: AsyncSession) -> int:
    """Dimension of chunk_embeddings.embedding as declared in the database."""
    result = await session.execute(
        text(
            "select atttypmod from pg_attribute "
            "where attrelid = 'chunk_embeddings'::regclass and attname = 'embedding'"
        )
    )
    return int(result.scalar_one())


async def check_dimensions(
    session: AsyncSession, provider: EmbeddingProvider, configured: int
) -> None:
    """Refuse to run when provider, EMBEDDING_DIM, code and database disagree (DEC-014)."""
    db_dim = await database_vector_dim(session)
    values = {
        "provider": provider.dim,
        "EMBEDDING_DIM": configured,
        "app.db.tables.EMBEDDING_DIM": EMBEDDING_DIM,
        "database column": db_dim,
    }
    if len(set(values.values())) != 1:
        detail = ", ".join(f"{k}={v}" for k, v in values.items())
        raise DimensionMismatchError(
            f"embedding dimensions disagree ({detail}). To change the size, add a migration that "
            "alters chunk_embeddings.embedding, update EMBEDDING_DIM and re-run seed_vectors."
        )


async def _embed_with_retry(
    provider: EmbeddingProvider,
    texts: list[str],
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> list[list[float]]:
    delay = 1.0
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            vectors = await provider.embed(texts)
        except FatalLLMError:
            raise  # bad key, unknown model, wrong dimension: retrying cannot help
        except Exception:
            if attempt == MAX_ATTEMPTS:
                raise
            await sleep(delay)
            delay *= 2
            continue
        if len(vectors) != len(texts) or any(len(v) != provider.dim for v in vectors):
            raise DimensionMismatchError("provider returned vectors of the wrong count or size")
        return vectors
    raise AssertionError("unreachable")


async def embed_pending(
    session: AsyncSession,
    provider: EmbeddingProvider,
    *,
    batch_size: int = BATCH_SIZE,
    limit: int | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> EmbedResult:
    """Embed every chunk whose vector in the provider's space is missing or stale. Commits after
    each batch, so an interrupted run resumes where it stopped."""
    total = (await session.execute(select(func.count()).select_from(content_chunks))).scalar_one()
    this_space = and_(
        chunk_embeddings.c.chunk_id == content_chunks.c.id,
        chunk_embeddings.c.embedding_model == provider.model,
    )
    pending = chunk_embeddings.c.chunk_id.is_(
        None
    ) | chunk_embeddings.c.content_hash.is_distinct_from(content_chunks.c.content_hash)
    embedded = batches = 0
    while limit is None or embedded < limit:
        take = batch_size if limit is None else min(batch_size, limit - embedded)
        rows = (
            await session.execute(
                select(
                    content_chunks.c.id,
                    content_chunks.c.heading,
                    content_chunks.c.text,
                    content_chunks.c.content_hash,
                    concepts.c.name,
                )
                .select_from(
                    content_chunks.join(
                        concepts, concepts.c.id == content_chunks.c.concept_id
                    ).outerjoin(chunk_embeddings, this_space)
                )
                .where(pending)
                .order_by(content_chunks.c.id)
                .limit(take)
            )
        ).all()
        if not rows:
            break
        inputs = [f"{r.name} - {r.heading}\n{r.text}" for r in rows]
        vectors = await _embed_with_retry(provider, inputs, sleep)
        for r, vec in zip(rows, vectors, strict=True):
            await store_embedding(session, r.id, provider.model, vec, r.content_hash)
        await session.commit()
        embedded += len(rows)
        batches += 1
    await session.commit()  # end the read transaction so callers can begin their own
    return EmbedResult(embedded=embedded, skipped_unchanged=total - embedded, batches=batches)
