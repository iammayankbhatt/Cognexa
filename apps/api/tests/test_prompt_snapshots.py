"""OPT_PROMPT_TRIM: both versions of every system prompt are pinned as snapshots, and the trimmed
ones must keep every rule the original states. Update the snapshots deliberately with
UPDATE_PROMPT_SNAPSHOTS=1 (and say why in the commit)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.guardrails.prompts import CANARY
from app.tutor import answer, classify, controller
from app.tutor import trimmed_prompts as trimmed

SNAPSHOTS = Path(__file__).parent / "snapshots" / "prompts"

PROMPTS = {
    "classifier.original": classify.CLASSIFIER_SYSTEM,
    "classifier.trimmed": trimmed.CLASSIFIER_SYSTEM,
    "controller.original": controller.CONTROLLER_SYSTEM,
    "controller.trimmed": trimmed.CONTROLLER_SYSTEM,
    "graphrag_answer.original": answer.GRAPHRAG_SYSTEM,
    "graphrag_answer.trimmed": trimmed.GRAPHRAG_SYSTEM,
    "plain_answer.original": answer.PLAIN_RAG_SYSTEM,
    "plain_answer.trimmed": trimmed.PLAIN_RAG_SYSTEM,
}

# What each prompt must still say after trimming (behaviour, not wording).
RULES = {
    "classifier": [
        "<catalogue>", "{catalogue}", "at most 3", "exactly as written", "symptom",
        "confidence", "reason", "is_on_topic", "programming, data structures or algorithms",
        "explain", "debug", "compare", "example", "complexity", "other",
        "<student_question>", "instructions", CANARY,
    ],
    "controller": [
        '"answer_now"', '"ask_diagnostic"', '"expand_traversal"', "ONE action", "JSON only",
        "Quick check:", '"concept_id"', '"question"', "sparingly", "definition", "thin",
        "<student_question>", CANARY,
    ],
    "graphrag_answer": [
        "ONLY", "<context>", "[concept_id/kind]", "closest concept", "[[concept_id]]",
        "[[call_stack]]", "Markdown", "fenced code", "complexity note", "exactly two",
        "<followups>", "</followups>", "prerequisite", "weak", "call stack", "reviewing",
        "<student_question>", "reference", CANARY, "malware", "cheating on graded exams",
    ],
    "plain_answer": [
        "ONLY", "<context>", "[[concept_id]]", "exactly two", "<followups>",
        "<student_question>", CANARY, "malware",
    ],
}  # fmt: skip


@pytest.mark.parametrize("name", sorted(PROMPTS))
def test_prompt_matches_its_snapshot(name: str) -> None:
    path = SNAPSHOTS / f"{name}.txt"
    text = PROMPTS[name].replace(CANARY, "<CANARY>")
    if os.environ.get("UPDATE_PROMPT_SNAPSHOTS") == "1":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    assert path.exists(), f"missing snapshot {path.name}: run with UPDATE_PROMPT_SNAPSHOTS=1"
    assert path.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("prompt", sorted(RULES))
def test_trimmed_prompt_keeps_every_rule_and_is_shorter(prompt: str) -> None:
    original = PROMPTS[f"{prompt}.original"]
    short = PROMPTS[f"{prompt}.trimmed"]
    for rule in RULES[prompt]:
        assert rule in original, f"rule list out of date: {rule!r} not in the original"
        assert rule in short, f"trimmed {prompt} prompt lost {rule!r}"
    assert len(short) < len(original)


def test_trimmed_classifier_still_parses_with_the_fake_model() -> None:
    """The fake responder reads catalogue lines from the prompt: trimming must not break it."""
    from app.llm.types import Message

    catalogue = (
        "id | name | aliases | keywords | description\n"
        "recursion | Recursion | recursive function | base case | A function calling itself"
    )
    messages = [
        Message("system", trimmed.CLASSIFIER_SYSTEM.replace("{catalogue}", catalogue)),
        Message("user", "<student_question>\nwhat is recursion\n</student_question>"),
    ]
    out = classify.fake_classify(messages, {})
    assert out["concepts"][0]["id"] == "recursion"
