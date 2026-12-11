"""The plain-RAG baseline: embed the question, take the top-k chunks by cosine similarity.

It searches the SAME chunks as GraphRAG (content_chunks in Postgres, embedded by
seed_vectors.py), under the same token budget and answer prompt minus the graph instructions, so
evaluation compares retrieval strategies and nothing else.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from sqlalchemy import and_, select

from app.content.vectors import is_current
from app.db.session import Database
from app.db.tables import chunk_embeddings, content_chunks
from app.graph.repository import ChunkRecord
from app.llm.embeddings import EmbeddingProvider
from app.tutor.catalogue import cosine


class EmbeddingSpaceEmptyError(RuntimeError):
    """Nothing is embedded with the active model, so plain RAG cannot search."""

    def __init__(self, model: str) -> None:
        super().__init__(
            f"No course notes are embedded with the model '{model}' yet. An admin needs to run "
            "scripts/seed_vectors.py for that embedding provider, or choose another embedding "
            "model on the AI providers page."
        )
        self.model = model


class VectorSearch(Protocol):
    async def search(
        self, subject_id: str, vector: list[float], k: int, model: str
    ) -> list[tuple[ChunkRecord, float]]: ...


def _record(row: object) -> ChunkRecord:
    m = row._mapping  # type: ignore[attr-defined]
    return ChunkRecord(
        id=m["id"], concept_id=m["concept_id"], subject_id=m["subject_id"], kind=m["kind"],
        heading=m["heading"], text=m["text"], order=m["order"], reviewed=m["reviewed"],
    )  # fmt: skip


class PgVectorSearch:
    """Cosine distance (`<=>`) over chunk_embeddings, only in the active embedding model's space
    (a model switch must not mix vector spaces) and only over vectors of the present text."""

    def __init__(self, db: Database) -> None:
        self.db = db

    async def search(
        self, subject_id: str, vector: list[float], k: int, model: str
    ) -> list[tuple[ChunkRecord, float]]:
        distance = chunk_embeddings.c.embedding.cosine_distance(vector).label("distance")
        c = content_chunks.c
        columns = [c.id, c.concept_id, c.subject_id, c.kind, c.heading, c.text, c.order, c.reviewed]
        query = (
            select(*columns, distance)
            .join(
                chunk_embeddings,
                and_(
                    chunk_embeddings.c.chunk_id == c.id,
                    chunk_embeddings.c.embedding_model == model,
                    is_current(),
                ),
            )
            .where(c.subject_id == subject_id)
            .order_by(distance)
            .limit(max(1, min(k, 50)))
        )
        async with self.db.sessions()() as session:
            rows = (await session.execute(query)).all()
        if not rows:
            raise EmbeddingSpaceEmptyError(model)
        return [(_record(r), round(1.0 - float(r.distance), 4)) for r in rows]


class InMemoryVectorSearch:
    """Brute-force cosine over chunks embedded on first use (offline evaluation and tests)."""

    def __init__(
        self,
        chunks: Iterable[ChunkRecord],
        embedder: EmbeddingProvider,
        names: dict[str, str] | None = None,
    ) -> None:
        self.chunks = list(chunks)
        self.embedder = embedder
        self.names = names or {}
        self._vectors: list[list[float]] | None = None

    async def search(
        self, subject_id: str, vector: list[float], k: int, model: str
    ) -> list[tuple[ChunkRecord, float]]:
        if self._vectors is None:
            self._vectors = await self.embedder.embed(
                # same input format as seed_vectors.py (app.content.vectors)
                [
                    f"{self.names.get(c.concept_id, c.concept_id)} - {c.heading}\n{c.text}"
                    for c in self.chunks
                ]
            )
        scored = [
            (c, round(cosine(vector, v), 4))
            for c, v in zip(self.chunks, self._vectors, strict=True)
            if c.subject_id == subject_id
        ]
        scored.sort(key=lambda t: -t[1])
        return scored[: max(1, k)]
