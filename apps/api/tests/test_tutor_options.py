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


# ---------------------------------------------------------------- (a) catalogue shortlist

SHORT = TutorOptions(opt_catalogue_shortlist=True, shortlist_k=5)


def catalogue_lines(text: str) -> list[str]:
    body = text.split("<catalogue>")[1].split("</catalogue>")[0]
    return [line for line in body.strip().splitlines()[1:] if line.strip()]  # minus header


async def test_shortlist_shows_only_the_top_k_candidates(dsa: InMemoryGraph) -> None:
    full, pf = make(dsa)
    short, ps = make(dsa, options=SHORT)
    q = "How does binary search find an element in a sorted array?"
    a = await final(full, TurnInput(question=q, agentic=False))
    b = await final(short, TurnInput(question=q, agentic=False))
    all_lines = catalogue_lines(pf.calls[0][0][0].content)
    short_lines = catalogue_lines(ps.calls[0][0][0].content)
    assert len(all_lines) == len(dsa.concepts) and len(short_lines) == 5
    assert a.trace.shortlist is None and b.trace.shortlist is not None
    assert len(b.trace.shortlist) == 5 and "binary_search" in b.trace.shortlist
    assert b.trace.matched[0].id == "binary_search"
    assert len(ps.calls[0][0][0].content) < len(pf.calls[0][0][0].content) / 5


async def test_shortlist_follows_the_conversation_for_a_follow_up(dsa: InMemoryGraph) -> None:
    from app.llm.types import Message

    short, _ = make(dsa, options=SHORT)
    history = [Message("user", "What is a hash table?"), Message("assistant", "A hash table...")]
    done = await final(short, TurnInput(question="Why is that fast?", history=history,
                                        agentic=False))  # fmt: skip
    assert done.trace.shortlist is not None and "hash_tables" in done.trace.shortlist


async def test_no_shortlist_when_the_embedding_search_fails(
    dsa: InMemoryGraph, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Full-text search does not stem ("queues" misses the alias "queue"), so a shortlist from
    full-text alone could hide the right concept from the classifier: show the full catalogue."""
    from app.tutor.catalogue import Catalogue

    async def broken(*_: object, **__: object) -> list[tuple[str, float]]:
        raise RuntimeError("embeddings down")

    monkeypatch.setattr(Catalogue, "nearest", broken)
    short, ps = make(dsa, options=SHORT)
    done = await final(short, TurnInput(question="explain binary search", agentic=False))
    assert done.trace.shortlist is None
    assert len(catalogue_lines(ps.calls[0][0][0].content)) == len(dsa.concepts)


# ---------------------------------------------------------------- (b) skip the classifier

DIJKSTRA = "Explain Dijkstra shortest path algorithm"  # full-text and embeddings agree
SKIP = TutorOptions(
    opt_skip_classifier_when_confident=True,
    skip_min_similarity=0.0,
    skip_min_margin=0.0,
    skip_embedding_model="fake:fake-embedding",
)


async def test_decisive_ranking_skips_the_classifier_call(dsa: InMemoryGraph) -> None:
    pipeline, provider = make(dsa, options=SKIP)
    q = DIJKSTRA
    done = await final(pipeline, TurnInput(question=q, agentic=False))
    assert done.trace.classifier_skipped and done.trace.classification_path == "hybrid"
    assert [m.id for m in done.trace.matched] == ["dijkstra"]
    assert "classifier" not in roles(done) and roles(done) == ["answer"]
    titles = [opts.json_schema.get("title") for _, opts in provider.calls if opts.json_schema]
    assert "Classification" not in titles


async def test_skip_needs_thresholds_for_the_active_embedding_model(dsa: InMemoryGraph) -> None:
    other = SKIP.with_(skip_embedding_model="gemini:gemini-embedding-001")
    pipeline, _ = make(dsa, options=other)
    q = DIJKSTRA
    done = await final(pipeline, TurnInput(question=q, agentic=False))
    assert not done.trace.classifier_skipped and roles(done)[0] == "classifier"


async def test_skip_never_happens_for_a_follow_up_or_a_strict_threshold(
    dsa: InMemoryGraph,
) -> None:
    from app.llm.types import Message

    pipeline, _ = make(dsa, options=SKIP)
    history = [Message("user", "What is recursion?"), Message("assistant", "Recursion is...")]
    q = DIJKSTRA
    done = await final(pipeline, TurnInput(question=q, history=history, agentic=False))
    assert not done.trace.classifier_skipped
    strict, _ = make(dsa, options=SKIP.with_(skip_min_similarity=0.99))
    done = await final(strict, TurnInput(question=q, agentic=False))
    assert not done.trace.classifier_skipped


def test_decisive_rule_by_hand() -> None:
    from app.tutor.hybrid import HybridRanking, SkipThresholds

    t = SkipThresholds(0.7, 0.05, "p:m")
    r = HybridRanking(fulltext=[("a", 3.0)], embedding=[("a", 0.80), ("b", 0.74)])
    assert t.decisive(r, "p:m") == "a"
    assert t.decisive(r, "p:other") is None  # tuned for another model
    assert t.decisive(HybridRanking([("a", 3.0)], [("a", 0.80), ("b", 0.76)]), "p:m") is None
    assert t.decisive(HybridRanking([("b", 3.0)], [("a", 0.80), ("b", 0.70)]), "p:m") is None
    assert t.decisive(HybridRanking([("a", 3.0)], [("a", 0.69), ("b", 0.10)]), "p:m") is None
    assert t.decisive(HybridRanking([], [("a", 0.95)]), "p:m") is None  # needs both signals


# ---------------------------------------------------------------- (c) budget by intent


async def test_intent_budget_shrinks_explain_and_keeps_debug(dsa: InMemoryGraph) -> None:
    opts = TutorOptions(opt_intent_budget=True, intent_budgets={"explain": 800, "debug": 3000})
    explain = "Can you explain what a binary search tree is?"
    a, _ = make(dsa, FakeProvider(script=[classification(("bst", 0.9), intent="explain")]),
                options=opts)  # fmt: skip
    b, _ = make(dsa, FakeProvider(script=[classification(("bst", 0.9), intent="explain")]))
    da = await final(a, TurnInput(question=explain, agentic=False))
    db = await final(b, TurnInput(question=explain, agentic=False))
    assert da.trace.budget_tokens == 800 and da.trace.used_tokens <= 800
    assert db.trace.budget_tokens == 3000 and db.trace.used_tokens > 800
    c, _ = make(dsa, FakeProvider(script=[classification(("recursion", 0.9), intent="debug")]),
                options=opts)  # fmt: skip
    dc = await final(c, TurnInput(question=CANONICAL, agentic=False))
    assert dc.trace.budget_tokens == 3000


def test_intent_budget_is_capped_and_off_by_default() -> None:
    assert TutorOptions().budget_for("explain", 3000) == 3000
    on = TutorOptions(opt_intent_budget=True, intent_budgets={"debug": 5000, "explain": 2000})
    assert on.budget_for("debug", 3000) == 3000 and on.budget_for("explain", 3000) == 2000
    assert on.budget_for("unknown", 3000) == 3000


# ---------------------------------------------------------------- (d) history compaction


def test_compact_history_keeps_last_two_exchanges_verbatim() -> None:
    from app.llm.types import Message
    from app.tutor.history import SUMMARY_HEADER, compact_history

    h = []
    for i in range(4):
        h += [Message("user", f"question {i}"),
              Message("assistant", f"answer {i} about [[topic_{i}]] and [[shared]] " + "x" * 500)]  # fmt: skip
    out = compact_history(h, keep=2)
    assert out[0].role == "user" and out[0].content.startswith(SUMMARY_HEADER)
    assert "question 0" in out[0].content and "topic_0, shared" in out[0].content
    assert "question 1" in out[0].content and "x" * 50 not in out[0].content
    assert out[2:] == h[4:]  # the last two exchanges, unchanged
    assert compact_history(h[:4], keep=2) == h[:4]  # nothing old enough to fold
    assert sum(len(m.content) for m in out) < sum(len(m.content) for m in h)


async def test_history_compaction_reaches_classifier_and_answer(dsa: InMemoryGraph) -> None:
    from app.llm.types import Message

    h = []
    for i in range(4):
        h += [Message("user", f"earlier question {i}"),
              Message("assistant", f"earlier answer {i} " + "y" * 800)]  # fmt: skip
    on, p_on = make(dsa, options=TutorOptions(opt_history_compact=True))
    off, p_off = make(dsa)
    await final(on, TurnInput(question=CANONICAL, history=h, agentic=False))
    await final(off, TurnInput(question=CANONICAL, history=h, agentic=False))
    answer_on, answer_off = p_on.calls[-1][0], p_off.calls[-1][0]
    assert sum(len(m.content) for m in answer_on) < sum(len(m.content) for m in answer_off) - 1000
    assert any("earlier answer 3" in m.content for m in answer_on)  # last turns stay
    assert not any("earlier answer 0" in m.content for m in answer_on)  # old ones folded


# ---------------------------------------------------------------- (f) cache order


async def test_cache_order_keeps_system_prompts_identical_across_questions(
    dsa: InMemoryGraph,
) -> None:
    opts = SHORT.with_(opt_prompt_cache_order=True)
    pipeline, provider = make(dsa, options=opts)
    await final(pipeline, TurnInput(question="How does binary search work?", agentic=False))
    await final(pipeline, TurnInput(question=CANONICAL, agentic=False))
    systems = [msgs[0].content for msgs, opt in provider.calls]
    classifier = [s for s, (_, o) in zip(systems, provider.calls, strict=True) if o.json_schema]
    answers = [s for s, (_, o) in zip(systems, provider.calls, strict=True) if not o.json_schema]
    assert len(set(classifier)) == 1 and len(set(answers)) == 1
    assert "Graph notes" in provider.calls[-1][0][-1].content  # moved to the user message
    # and the classification still works with the catalogue in the user message
    assert "<catalogue>" in provider.calls[0][0][-1].content


# ---------------------------------------------------------------- (g) reasoning effort


class EffortRecorder(FakeProvider):
    def __init__(self) -> None:
        super().__init__()
        self.efforts: list[tuple[str, str | None]] = []

    async def complete(self, messages, options):  # type: ignore[no-untyped-def]
        self.efforts.append(("complete", options.reasoning_effort))
        return await super().complete(messages, options)

    async def stream(self, messages, options):  # type: ignore[no-untyped-def]
        self.efforts.append(("stream", options.reasoning_effort))
        async for event in super().stream(messages, options):
            yield event


@pytest.mark.parametrize(("effort", "expected"), [("", None), ("low", "low")])
async def test_reasoning_effort_goes_to_classifier_and_controller_only(
    dsa: InMemoryGraph, effort: str, expected: str | None
) -> None:
    provider = EffortRecorder()
    pipeline, _ = make(dsa, provider, TutorOptions(opt_reasoning_effort=effort))
    done = await final(pipeline, TurnInput(question=CANONICAL, agentic=True))
    assert roles(done)[0] == "classifier" and "controller" in roles(done)
    json_calls = [e for kind, e in provider.efforts if kind == "complete"]
    answer_calls = [e for kind, e in provider.efforts if kind == "stream"]
    assert json_calls and set(json_calls) == {expected}
    assert answer_calls == [None]  # the answer always uses the provider default
