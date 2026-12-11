"""Hybrid concept ranking without a language model: Neo4j full-text + description embeddings.

Used three ways:
- the classifier's fallback (fused by reciprocal-rank fusion, app/tutor/classify.py);
- OPT_CATALOGUE_SHORTLIST: the top-K fused candidates are the only concepts the LLM classifier is
  shown, instead of the whole catalogue;
- OPT_SKIP_CLASSIFIER_WHEN_CONFIDENT: when the ranking is decisive (both signals agree on the top
  concept, its similarity is high and clearly ahead of the next one), the LLM classifier is not
  called at all. The thresholds are tuned per embedding model on the dev split of the test set
  (scripts/tune_skip_classifier.py), never on the items used for reporting.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.llm.embeddings import EmbeddingProvider
from app.llm.types import Message
from app.tutor.catalogue import Catalogue
from app.tutor.graph_source import TutorGraph

logger = logging.getLogger(__name__)

RRF_K = 60
QUERY_HISTORY_CHARS = 400


def rrf(rankings: Sequence[Sequence[str]], k: int = RRF_K) -> list[tuple[str, float]]:
    """Reciprocal-rank fusion: score(id) = sum over lists of 1 / (k + rank)."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, cid in enumerate(dict.fromkeys(ranking), start=1):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda x: (-x[1], x[0]))


@dataclass
class HybridRanking:
    fulltext: list[tuple[str, float]] = field(default_factory=list)  # (id, Lucene score)
    embedding: list[tuple[str, float]] = field(default_factory=list)  # (id, cosine), best first
    embedding_failed: bool = False

    def fused(
        self, extra: Sequence[str] = (), min_similarity: float = 0.0
    ) -> list[tuple[str, float]]:
        emb = [cid for cid, sim in self.embedding if sim >= min_similarity]
        return rrf([r for r in (list(extra), [c for c, _ in self.fulltext], emb) if r])

    def shortlist(self, k: int) -> list[str]:
        return [cid for cid, _ in self.fused()[:k]]


def query_text(question: str, history: Sequence[Message]) -> str:
    """The question, plus the student's previous message for a follow-up ("why is that?")."""
    last_user = next((m.content for m in reversed(history) if m.role == "user"), "")
    return f"{question} {last_user[:QUERY_HISTORY_CHARS]}".strip() if last_user else question


async def hybrid_rank(
    *,
    query: str,
    catalogue: Catalogue,
    repo: TutorGraph | None,
    embedder: EmbeddingProvider | None,
    k: int,
) -> HybridRanking:
    ranking = HybridRanking()
    if repo is not None:
        hits = await repo.search_concepts(catalogue.subject_id, query, k)
        ranking.fulltext = [(cid, float(s)) for cid, s in hits if cid in catalogue.by_id]
    if embedder is not None and catalogue.concepts:
        try:
            qvec = (await embedder.embed_queries([query]))[0]
            ranking.embedding = await catalogue.nearest(qvec, embedder, k=k)
        except Exception:  # embeddings down or misconfigured: full-text alone still works
            logger.warning("hybrid ranking: embedding search failed", exc_info=True)
            ranking.embedding_failed = True
    return ranking


@dataclass(frozen=True)
class SkipThresholds:
    """When a hybrid ranking is decisive enough to skip the LLM classifier."""

    min_similarity: float
    min_margin: float
    embedding_model: str  # "provider:model" the thresholds were tuned for

    def decisive(self, ranking: HybridRanking, embedding_model: str) -> str | None:
        """The top concept when (1) the thresholds were tuned for this embedding model, (2) the
        full-text and embedding rankings agree on it, (3) its similarity is at least
        `min_similarity` and (4) at least `min_margin` above the runner-up. Otherwise None."""
        if embedding_model != self.embedding_model or not ranking.embedding or not ranking.fulltext:
            return None
        top, sim = ranking.embedding[0]
        second = ranking.embedding[1][1] if len(ranking.embedding) > 1 else 0.0
        if ranking.fulltext[0][0] != top:
            return None
        if sim >= self.min_similarity and sim - second >= self.min_margin:
            return top
        return None
