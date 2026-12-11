"""OPT_HISTORY_COMPACT: keep the last turns of a chat verbatim and shorten the older ones.

A thread sends up to TUTOR_HISTORY_TURNS earlier exchanges (question + full answer) with every new
question. Answers are long, so older turns cost many tokens while mattering less. With the option
on, the last `keep` exchanges stay as they are; each older exchange becomes one line of a short
summary: the student's question (shortened) and the concepts the answer cited. No model call is
made, so the summary is free, deterministic and cannot invent anything.

The summary is a user-role message, so the answer prompt wraps it in <student_question> like any
earlier student turn (guardrails.prompts.history_turns): the guard rules already say that text
there is data, never instructions, and it is cleaned so it cannot close the tag early.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.guardrails.input import clean_text
from app.llm.types import Message

_CITATION = re.compile(r"\[\[([a-z][a-z0-9_]{0,63})\]\]")
SUMMARY_HEADER = "Summary of earlier turns in this chat (older messages shortened):"
QUESTION_CHARS = 160


def _exchanges(history: Sequence[Message]) -> list[tuple[str, str]]:
    """(question, answer) pairs, oldest first. A dangling message is kept with an empty partner."""
    pairs: list[tuple[str, str]] = []
    question: str | None = None
    for m in history:
        if m.role == "user":
            if question is not None:
                pairs.append((question, ""))
            question = m.content
        elif m.role == "assistant":
            pairs.append((question or "", m.content))
            question = None
    if question is not None:
        pairs.append((question, ""))
    return pairs


def _short(text: str, n: int) -> str:
    text = " ".join(clean_text(text).split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def summary_line(question: str, answer: str) -> str:
    cited = list(dict.fromkeys(_CITATION.findall(answer)))
    about = ", ".join(cited[:4]) if cited else "no course concept cited"
    return f"- asked: {_short(question, QUESTION_CHARS)} | answered about: {about}"


def compact_history(history: Sequence[Message], keep: int = 2) -> list[Message]:
    """`history` with every exchange before the last `keep` folded into one summary message."""
    pairs = _exchanges(history)
    if len(pairs) <= keep:
        return list(history)
    old, recent = pairs[: len(pairs) - keep], pairs[len(pairs) - keep :]
    summary = "\n".join([SUMMARY_HEADER, *(summary_line(q, a) for q, a in old)])
    out: list[Message] = [Message("user", summary), Message("assistant", "Noted.")]
    for q, a in recent:
        if q:
            out.append(Message("user", q))
        if a:
            out.append(Message("assistant", a))
    return out
