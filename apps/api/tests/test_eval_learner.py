"""The evaluation-learner rule (evaluation/learner.py, DEC-085): a quick check is answered with a
fixed reply, the continuation's answer is scored and both turns' calls are counted."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evaluation.learner import QUICK_CHECK_REPLY, run_item  # noqa: E402

from app.graph.memory import InMemoryGraph  # noqa: E402
from app.llm.fake import FakeProvider  # noqa: E402
from app.tutor.pipeline import TurnInput  # noqa: E402
from tests.test_tutor_options import make  # noqa: E402
from tests.test_tutor_pipeline import CANONICAL, classification  # noqa: E402

ASK = json.dumps(
    {
        "action": "ask_diagnostic",
        "reason": "call stack is weak",
        "question": "Quick check: what does the call stack hold?",
        "concept_id": "call_stack",
    }
)


@pytest.fixture(scope="module")
def dsa() -> InMemoryGraph:
    return InMemoryGraph.from_subject("dsa")


async def test_quick_check_gets_the_fixed_reply_and_the_answer_is_scored(
    dsa: InMemoryGraph,
) -> None:
    provider = FakeProvider(script=[classification(("recursion", 0.9), intent="debug"), ASK])
    pipeline, _ = make(dsa, provider)
    turn = TurnInput(question=CANONICAL, agentic=True, use_cache=False)
    out = await run_item(pipeline, turn)
    assert out.turns == 2 and out.quick_check and out.quick_check.startswith("Quick check:")
    assert out.first is not None and out.first.answer is None
    assert out.final is not None and out.final.answer is not None
    assert out.final.trace.diagnostic_reply == QUICK_CHECK_REPLY
    assert out.final.trace.classification_path == "continued"
    # first turn: classifier + controller; continuation: the answer only. All metered.
    assert [c.role for c in turn.calls] == ["classifier", "controller", "answer"]
    assert [c.role for c in out.calls] == ["classifier", "controller", "answer"]
    # the model saw the quick-check exchange
    prompt = provider.calls[-1][0][-1].content
    assert QUICK_CHECK_REPLY in prompt and "Quick check:" in prompt


async def test_turn_without_quick_check_is_one_turn(dsa: InMemoryGraph) -> None:
    pipeline, _ = make(dsa)
    turn = TurnInput(question=CANONICAL, agentic=False, use_cache=False)
    out = await run_item(pipeline, turn)
    assert out.turns == 1 and out.quick_check is None and out.final is out.first
    assert out.final is not None and out.final.answer is not None


async def test_retrieval_only_records_the_quick_check_without_answering(dsa: InMemoryGraph) -> None:
    provider = FakeProvider(script=[classification(("recursion", 0.9), intent="debug"), ASK])
    pipeline, _ = make(dsa, provider)
    turn = TurnInput(question=CANONICAL, agentic=True, use_cache=False, answer=False)
    out = await run_item(pipeline, turn)
    assert out.turns == 1 and out.quick_check is not None
    assert "answer" not in [c.role for c in turn.calls]
