"""F2 token options of the tutor pipeline, on the real DSA graph (in memory) with the FakeProvider.

Each optimisation flag is tested on and off: off must reproduce the baseline behaviour exactly."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from app.graph.memory import InMemoryGraph
from app.llm.embeddings import FakeEmbeddingProvider
from app.llm.fake import FakeProvider
from app.llm.router import LLMRouter
from app.tutor.catalogue import CatalogueCache
from app.tutor.options import TutorOptions
from app.tutor.pipeline import DoneEvent, Event, TurnInput, TutorPipeline
from app.tutor.plain_rag import InMemoryVectorSearch
from tests.test_tutor_pipeline import CANONICAL, classification


@pytest.fixture(scope="module")
def dsa() -> InMemoryGraph:
    return InMemoryGraph.from_subject("dsa")


def make(
    graph: InMemoryGraph,
    provider: FakeProvider | None = None,
    options: TutorOptions | None = None,
    budget: int = 3000,
) -> tuple[TutorPipeline, FakeProvider]:
    provider = provider or FakeProvider()
    embedder = FakeEmbeddingProvider(dim=64)
    chunks = [c for cs in graph.chunks.values() for c in cs]

    async def no_sleep(_: float) -> None:
        return None

    pipeline = TutorPipeline(
        graph=graph,
        llm=LLMRouter([provider], sleep=no_sleep),
        embedder=embedder,
        vectors=InMemoryVectorSearch(
            chunks, embedder, {c.id: c.name for c in graph.concepts.values()}
        ),
        catalogues=CatalogueCache(),
        context_budget=budget,
        options=options,
    )
    return pipeline, provider


async def final(pipeline: TutorPipeline, turn: TurnInput) -> DoneEvent:
    events: list[Event] = [e async for e in pipeline.run(turn)]
    last = events[-1]
    assert isinstance(last, DoneEvent)
    return last


def roles(done: DoneEvent) -> Sequence[str]:
    return [c.role for c in done.calls]


# ---------------------------------------------------------------- accounting


async def test_every_call_of_a_turn_is_tagged_with_its_role(dsa: InMemoryGraph) -> None:
    pipeline, _ = make(dsa)
    done = await final(pipeline, TurnInput(question=CANONICAL, agentic=True))
    assert roles(done)[0] == "classifier" and roles(done)[-1] == "answer"
    assert set(roles(done)) <= {"classifier", "controller", "answer"}
    assert [c.role for c in done.trace.calls] == list(roles(done))
    for call in done.trace.calls:
        assert call.est_tokens_in > 0 and not call.usage_reported  # fake: estimate only


async def test_default_options_keep_the_baseline_prompt(dsa: InMemoryGraph) -> None:
    a, pa = make(dsa, FakeProvider(script=[classification(("recursion", 0.9))]))
    b, pb = make(
        dsa, FakeProvider(script=[classification(("recursion", 0.9))]), options=TutorOptions()
    )
    await final(a, TurnInput(question=CANONICAL, agentic=False))
    await final(b, TurnInput(question=CANONICAL, agentic=False))
    assert pa.calls == pb.calls


async def test_retrieval_only_turn_makes_no_answer_call(dsa: InMemoryGraph) -> None:
    pipeline, provider = make(dsa, FakeProvider(script=[classification(("recursion", 0.9))]))
    done = await final(pipeline, TurnInput(question=CANONICAL, agentic=False, answer=False))
    assert done.answer is None and done.content == "" and len(provider.calls) == 1
    assert "call_stack" in {c.concept_id for c in done.trace.chunks}  # retrieval still ran
