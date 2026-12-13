"""Exporting admin content edits back to git (LIM-039): pure rewrite functions."""

from __future__ import annotations

import yaml

from app.content.export import (
    current_question,
    current_section,
    question_dict,
    replace_question,
    replace_section,
)
from app.content.models import QuestionFile
from app.content.notes import parse_note

NOTE = """---
id: demo
name: "Demo"
cluster: foundations
reviewed: false
sources:
  - "Some book"
---

## Overview
Old overview text.

```python
## not a heading
```

## Intuition
Old intuition.

## How It Works
Mechanism.
"""

QFILE = """concept_id: demo
questions:
  - id: demo-q01
    type: true_false
    difficulty: 1
    prompt: "Is a stack last in, first out?"
    answer: true
    explanation: "A stack removes the most recently pushed item first, which is LIFO."

  - id: demo-q02
    type: true_false
    difficulty: 1
    prompt: "Is a queue last in, first out?"
    answer: false
    explanation: "A queue removes the oldest item first, which is FIFO, not LIFO."
"""

ROW = {
    "id": "demo-q01",
    "type": "true_false",
    "difficulty": 2,
    "prompt": "Is a stack last in, first out? (edited)",
    "code": None,
    "language": "python",
    "options": None,
    "answer": True,
    "explanation": "A stack removes the most recently pushed item first, which is LIFO.",
    "rubric": None,
    "misconception_tag": None,
    "diagnoses_prereq": None,
}


def test_replace_section_touches_only_that_section() -> None:
    out = replace_section(NOTE, "overview", "Overview", "New overview.\n\nSecond paragraph.")
    assert current_section(out, "overview") == ("Overview", "New overview.\n\nSecond paragraph.")
    assert current_section(out, "intuition") == ("Intuition", "Old intuition.")
    assert current_section(out, "mechanism") == ("How It Works", "Mechanism.")
    assert out.startswith(NOTE.split("## Overview")[0])
    assert parse_note(out).frontmatter.id == "demo"


def test_replace_section_ignores_heading_lookalikes_in_code_fences() -> None:
    out = replace_section(NOTE, "intuition", "Intuition", "New.")
    assert "## not a heading" in out
    assert current_section(out, "overview") == current_section(NOTE, "overview")


def test_replace_question_swaps_one_block_and_validates() -> None:
    out = replace_question(QFILE, question_dict(ROW))
    qs = yaml.safe_load(out)["questions"]
    assert [q["id"] for q in qs] == ["demo-q01", "demo-q02"]
    assert qs[0]["prompt"].endswith("(edited)") and qs[0]["difficulty"] == 2
    assert qs[1] == yaml.safe_load(QFILE)["questions"][1]
    QuestionFile.model_validate(yaml.safe_load(out))


def test_new_admin_question_is_appended_and_unchanged_one_is_detected() -> None:
    new = question_dict({**ROW, "id": "demo-q03"})
    out = replace_question(QFILE, new)
    assert [q["id"] for q in yaml.safe_load(out)["questions"]] == [
        "demo-q01",
        "demo-q02",
        "demo-q03",
    ]
    same = current_question(QFILE, "demo-q02")
    assert same is not None and same["answer"] is False
    assert current_question(QFILE, "demo-q09") is None
