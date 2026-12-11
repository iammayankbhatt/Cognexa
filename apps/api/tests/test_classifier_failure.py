"""BUG-069: the classifier's JSON reply was cut off by a 300-token cap on a reasoning model
(gpt-oss-120b spends 200-330 output tokens on reasoning first). Groq answered HTTP 400
"Failed to validate JSON", a fatal error, and the pipeline fell back to the hybrid ranking without
a trace of why. Now the caps leave room for reasoning and a failed classifier call is recorded."""

from __future__ import annotations

import json
from collections.abc import Sequence

import pytest

from app.graph.memory import InMemoryGraph
from app.llm.errors import FatalLLMError
from app.llm.fake import FakeProvider
from app.llm.types import CallOptions, LLMResult, Message
from app.quiz.judge import JUDGE_MAX_TOKENS
from app.tutor.classify import CLASSIFIER_MAX_TOKENS
from app.tutor.controller import CONTROLLER_MAX_TOKENS
from app.tutor.pipeline import TurnInput
from tests.test_tutor_options import final, make
from tests.test_tutor_pipeline import CANONICAL

# Largest output seen on Groq for one classifier reply once it had room (ts-033: 416 tokens,
# 331 of them reasoning). The caps keep at least twice that.
LARGEST_SEEN_CLASSIFIER_OUTPUT = 416


def is_classifier(options: CallOptions) -> bool:
    return options.json_schema is not None and "is_on_topic" in json.dumps(options.json_schema)


class TruncatingClassifier(FakeProvider):
    """Fails the classifier call the way Groq does when the JSON was cut off."""

    async def complete(self, messages: Sequence[Message], options: CallOptions) -> LLMResult:
        if is_classifier(options):
            raise FatalLLMError(
                "Groq HTTP 400: Failed to validate JSON", provider=self.name, status=400
            )
        return await super().complete(messages, options)


class CapRecorder(FakeProvider):
    def __init__(self) -> None:
        super().__init__()
        self.caps: list[tuple[bool, int]] = []

    async def complete(self, messages: Sequence[Message], options: CallOptions) -> LLMResult:
        self.caps.append((is_classifier(options), options.max_tokens))
        return await super().complete(messages, options)


@pytest.fixture(scope="module")
def dsa() -> InMemoryGraph:
    return InMemoryGraph.from_subject("dsa")


async def test_failed_classifier_call_is_recorded_in_the_trace(dsa: InMemoryGraph) -> None:
    pipeline, _ = make(dsa, TruncatingClassifier())
    done = await final(pipeline, TurnInput(question=CANONICAL, agentic=False))
    trace = done.trace
    assert trace.classification_path == "hybrid"  # the fallback still answers the student
    assert trace.classifier_error is not None
    assert "Failed to validate JSON" in trace.classifier_error
    assert "classifier" not in [c.role for c in done.calls]


async def test_successful_classifier_leaves_no_error(dsa: InMemoryGraph) -> None:
    pipeline, _ = make(dsa)
    done = await final(pipeline, TurnInput(question=CANONICAL, agentic=False))
    assert done.trace.classifier_error is None


async def test_json_calls_leave_room_for_reasoning(dsa: InMemoryGraph) -> None:
    provider = CapRecorder()
    pipeline, _ = make(dsa, provider)
    await final(pipeline, TurnInput(question=CANONICAL, agentic=False))
    classifier_caps = [cap for is_clf, cap in provider.caps if is_clf]
    assert classifier_caps == [CLASSIFIER_MAX_TOKENS]
    for cap in (CLASSIFIER_MAX_TOKENS, CONTROLLER_MAX_TOKENS, JUDGE_MAX_TOKENS):
        assert cap >= 1.9 * LARGEST_SEEN_CLASSIFIER_OUTPUT
