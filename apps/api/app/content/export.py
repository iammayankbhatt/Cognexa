"""Write admin-console content edits back into the git sources (LIM-039).

Chunks and questions edited in the admin console live in the databases with `source = 'admin'`.
These pure functions rewrite only the affected section of a note (data/subjects/<s>/content/<c>.md)
or only the affected question block of a question file, so the rest of each file (frontmatter,
`ai_review`, comments, formatting) is untouched. `scripts/export_admin_content.py` does the I/O.
"""

from __future__ import annotations

from typing import Any

import yaml

from app.content.models import Question
from app.content.notes import KIND_BY_HEADING


def _h2_lines(lines: list[str]) -> list[tuple[int, str]]:
    """(line index, heading) of every H2 outside fenced code blocks."""
    out: list[tuple[int, str]] = []
    in_fence = False
    for i, line in enumerate(lines):
        if line.startswith("```"):
            in_fence = not in_fence
        elif not in_fence and line.startswith("## "):
            out.append((i, line[3:].strip()))
    return out


def current_section(note_text: str, kind: str) -> tuple[str, str] | None:
    """(heading, body) of the note's section of this kind, or None if it has none."""
    lines = note_text.replace("\r\n", "\n").split("\n")
    heads = _h2_lines(lines)
    for n, (i, heading) in enumerate(heads):
        if KIND_BY_HEADING.get(heading) == kind:
            end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
            return heading, "\n".join(lines[i + 1 : end]).strip()
    return None


def replace_section(note_text: str, kind: str, heading: str, text: str) -> str:
    """The note with its section of this kind replaced by `## heading` + text."""
    lines = note_text.replace("\r\n", "\n").split("\n")
    heads = _h2_lines(lines)
    for n, (i, old_heading) in enumerate(heads):
        if KIND_BY_HEADING.get(old_heading) == kind:
            end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
            block = [f"## {heading}", *text.strip().split("\n")]
            if end < len(lines):
                block.append("")
            return "\n".join(lines[:i] + block + lines[end:])
    raise KeyError(f"note has no section of kind '{kind}'")


def question_dict(row: dict[str, Any]) -> dict[str, Any]:
    """A database question row as the dict a question file holds (validated by Question)."""
    options = row.get("options")
    data: dict[str, Any] = {
        "id": row["id"],
        "type": row["type"],
        "difficulty": row["difficulty"],
        "prompt": row["prompt"],
    }
    if row.get("code"):
        data["code"] = row["code"]
        data["language"] = row.get("language") or "python"
    if options:
        data["options"] = [{k: v for k, v in o.items() if v is not None} for o in options]
    data["answer"] = row["answer"]
    data["explanation"] = row.get("explanation")
    if row.get("rubric"):
        data["rubric"] = row["rubric"]
    if row.get("misconception_tag"):
        data["misconception_tag"] = row["misconception_tag"]
    if row.get("diagnoses_prereq"):
        data["diagnoses_prereq"] = row["diagnoses_prereq"]
    Question.model_validate(data)  # refuse to write something the loader would reject
    return data


def render_question(data: dict[str, Any]) -> str:
    """The YAML text of one question as a list item indented like the question files."""
    dumped = yaml.safe_dump([data], sort_keys=False, allow_unicode=True, width=100)
    return "\n".join(("  " + ln) if ln else ln for ln in dumped.rstrip("\n").split("\n"))


def _block_bounds(lines: list[str], qid: str) -> tuple[int, int] | None:
    start = next((i for i, ln in enumerate(lines) if ln.strip() == f"- id: {qid}"), None)
    if start is None:
        return None
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("  - id:")), len(lines)
    )
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return start, end


def current_question(file_text: str, qid: str) -> dict[str, Any] | None:
    for q in (yaml.safe_load(file_text) or {}).get("questions", []):
        if q.get("id") == qid:
            return dict(q)
    return None


def replace_question(file_text: str, data: dict[str, Any]) -> str:
    """The question file with the block of `data['id']` replaced, or the question appended."""
    lines = file_text.replace("\r\n", "\n").rstrip("\n").split("\n")
    block = render_question(data).split("\n")
    bounds = _block_bounds(lines, data["id"])
    if bounds is None:
        return "\n".join([*lines, "", *block]) + "\n"
    start, end = bounds
    return "\n".join([*lines[:start], *block, *lines[end:]]) + "\n"
