"""ai_review records (DEC-090): AI review is recorded apart from human sign-off, and its status
cannot claim more than its counts show."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.content.models import AiReview, QuestionFile
from app.content.notes import parse_note_file


def review(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "status": "passed",
        "reviewer": "Claude Code (claude-opus-5-5)",
        "date": "2026-12-12",
        "checks": ["facts", "complexity"],
        "issues_fixed": 0,
    }
    return {**base, **over}


@pytest.mark.parametrize(
    ("over", "ok"),
    [
        ({}, True),
        ({"status": "fixed", "issues_fixed": 2}, True),
        ({"status": "flagged", "issues_fixed": 1, "open_flags": ["unsure about X"]}, True),
        ({"status": "passed", "issues_fixed": 1}, False),  # fixes made: must say fixed
        ({"status": "fixed", "open_flags": ["x"], "issues_fixed": 1}, False),  # flags win
        ({"status": "fixed", "issues_fixed": 0}, False),
        ({"checks": []}, False),
        ({"date": "12/12/2026"}, False),
        ({"reviewed": True}, False),  # no human field sneaks in
    ],
)
def test_status_follows_counts(over: dict[str, Any], ok: bool) -> None:
    if ok:
        AiReview.model_validate(review(**over))
    else:
        with pytest.raises(ValidationError):
            AiReview.model_validate(review(**over))


QUESTION = {
    "id": "arrays-q01",
    "type": "true_false",
    "difficulty": 1,
    "prompt": "Arrays store elements contiguously.",
    "answer": True,
    "explanation": "A static array occupies one contiguous block of memory.",
}


def test_question_file_ai_written_ids_must_exist() -> None:
    ok = {"concept_id": "arrays", "ai_review": review(ai_written=["arrays-q01"]),
          "questions": [QUESTION]}  # fmt: skip
    assert QuestionFile.model_validate(ok).ai_review is not None
    bad = {**ok, "ai_review": review(ai_written=["arrays-q99"])}
    with pytest.raises(ValidationError, match="unknown question ids"):
        QuestionFile.model_validate(bad)


def test_note_keeps_human_flag_apart(tmp_path: Path) -> None:
    sections = "\n\n".join(
        f"## {h}\ntext" for h in (
            "Overview", "Intuition", "How It Works", "Worked Example", "Code", "Complexity",
            "Common Mistakes & Misconceptions", "Builds On", "Leads To", "Check Yourself",
        )
    )  # fmt: skip
    path = tmp_path / "arrays.md"
    path.write_text(
        "---\nid: arrays\nname: Arrays\ncluster: foundations\nreviewed: false\n"
        "sources: [CLRS]\nai_review:\n  status: fixed\n  reviewer: Claude Code (m)\n"
        "  date: '2026-12-12'\n  checks: [facts]\n  issues_fixed: 1\n---\n\n" + sections,
        encoding="utf-8",
    )
    fm = parse_note_file(path).frontmatter
    assert fm.reviewed is False
    assert fm.ai_review is not None and fm.ai_review.status == "fixed"


def test_second_pass_is_recorded_without_changing_the_status_rule() -> None:
    """A later AI pass can clear flags and say who did it; the status still follows the counts."""
    r = AiReview.model_validate(
        review(status="fixed", issues_fixed=1, second_pass="claude-sonnet-5-5, 2026-12-12")
    )
    assert r.second_pass == "claude-sonnet-5-5, 2026-12-12" and r.open_flags == []
    with pytest.raises(ValidationError):  # clearing the flags does not make a file "passed" if
        AiReview.model_validate(review(status="passed", issues_fixed=1))  # it had fixes
