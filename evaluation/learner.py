"""The evaluation learner (DEC-085): one rule for every evaluation condition, in F2 and F5.

Learner profile: a brand-new student, with no mastery data. Every prerequisite then counts as
weak (app/tutor/traverse.py `is_weak`), so the agentic controller may ask a quick check question
instead of answering. The product does this on purpose; evaluation keeps that behaviour and does
not switch the quick check off.

Rule: when a turn ends with a quick check, the learner replies with the fixed text
QUICK_CHECK_REPLY and the tutor continues exactly as it does for a real student (the API's
continuation: same concepts and traversal, one answer call that sees the quick-check exchange).
The final answer is the one scored; retrieval quality (concept accuracy, prerequisite hit rate)
comes from the first turn, whose classification the continuation keeps; the tokens and latency
of BOTH turns count toward the item. Each record says whether a quick check was asked, so every
run reports its diagnostic rate.

"I'm not sure." is the honest reply of a learner with no recorded knowledge, and the same for
every item, model and condition, so it adds no variation between conditions.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field

from app.llm.types import LLMResult
from app.tutor.pipeline import Continuation, DoneEvent, TurnInput, TutorPipeline

QUICK_CHECK_REPLY = "I'm not sure."
LEARNER_PROFILE = "new student: no mastery data (every prerequisite counts as weak)"
RULE = "DEC-085: a quick check is answered with a fixed reply; the continuation's answer is scored"


@dataclass
class Outcome:
    first: DoneEvent | None  # the first turn (classification, retrieval, maybe a quick check)
    final: DoneEvent | None  # the turn whose answer is scored (the continuation, if any)
    quick_check: str | None = None  # the question the tutor asked, if it asked one
    calls: list[LLMResult] = field(default_factory=list)  # every call of both turns, in order
    turns: int = 1


async def _done(pipeline: TutorPipeline, turn: TurnInput) -> DoneEvent | None:
    final: DoneEvent | None = None
    async for event in pipeline.run(turn):
        if isinstance(event, DoneEvent):
            final = event
    return final


async def run_item(pipeline: TutorPipeline, turn: TurnInput) -> Outcome:
    """Run one evaluation item under the DEC-085 rule. LLMError propagates to the caller (the
    calls made so far stay in `turn.calls`)."""
    first = await _done(pipeline, turn)
    out = Outcome(first=first, final=first, calls=list(turn.calls))
    if first is None:
        return out
    asked = first.trace.diagnostic
    if not asked or not turn.answer:
        out.quick_check = asked or None
        return out
    second = dataclasses.replace(
        turn,
        question=QUICK_CHECK_REPLY,
        continuation=Continuation(trace=first.trace, asked=asked),
        calls=[],
    )
    try:
        out.final = await _done(pipeline, second)
    finally:
        out.calls += second.calls
        turn.calls.extend(second.calls)  # the caller meters both turns from turn.calls
    out.quick_check = asked
    out.turns = 2
    return out
