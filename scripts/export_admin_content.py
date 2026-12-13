"""Write admin-console content edits back into data/subjects/<subject>/ (LIM-039).

Chunks (`content_chunks.source = 'admin'`) and questions (`questions.source = 'admin'`) edited in
Admin -> Content live only in the database. This script reads them (read-only) and rewrites just the
matching note section or question block in git, so the next re-seed matches what students see.

Default is a dry run that prints what would change. Nothing is written without --apply, and every
written file is re-parsed with the content models afterwards.

  uv run --project apps/api python scripts/export_admin_content.py [--subject dsa] [--apply] [--allow-remote]

Not exported (listed in the report): chunks from approved LLM proposals (`source = 'llm'`, new
sections that the 10-section note template has no place for), chunks whose kind the note lacks, and
questions an admin deactivated (status is not stored in the files). The graph has its own export
(Admin -> Graph editor -> Export concepts.yaml). Production: COGNEXA_ENV_FILE=apps/api/.env.production
and --allow-remote.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import asyncpg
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
from app.core.config import Settings
from app.db.engine import to_asyncpg_dsn
from app.graph.loader import subject_dir

LOCAL = {"localhost", "127.0.0.1", "::1", "postgres", "host.docker.internal"}


def plan(subject: str, chunks: list[dict[str, Any]], questions: list[dict[str, Any]]):
    """(file -> new text, report lines). Pure apart from reading the git sources."""
    root = subject_dir(subject)
    texts: dict[Path, str] = {}
    changed: list[str] = []
    skipped: list[str] = []

    for c in chunks:
        path = root / "content" / f"{c['concept_id']}.md"
        kind = c["kind"]
        if not path.exists():
            skipped.append(f"chunk {c['id']}: no note file {path.name}")
            continue
        text = texts.get(path) or path.read_text(encoding="utf-8").replace("\r\n", "\n")
        cur = current_section(text, kind)
        if cur is None:
            skipped.append(f"chunk {c['id']}: the note has no '{kind}' section")
            continue
        if cur == (c["heading"], c["text"].strip()):
            continue
        texts[path] = replace_section(text, kind, c["heading"], c["text"])
        changed.append(f"chunk {c['id']}: '{c['heading']}' section differs from git")

    for q in questions:
        path = root / "questions" / f"{q['concept_id']}.yaml"
        if not path.exists():
            skipped.append(f"question {q['id']}: no question file {path.name}")
            continue
        if q["status"] != "active":
            skipped.append(
                f"question {q['id']}: status '{q['status']}' is not stored in the files"
            )
            continue
        text = texts.get(path) or path.read_text(encoding="utf-8").replace("\r\n", "\n")
        data = question_dict(q)
        if current_question(text, q["id"]) == data:
            continue
        texts[path] = replace_question(text, data)
        changed.append(f"question {q['id']}: differs from git (or is new)")
    return texts, changed, skipped


def check(texts: dict[Path, str]) -> list[str]:
    errors = []
    for path, text in texts.items():
        try:
            if path.suffix == ".md":
                parse_note(text)
            else:
                QuestionFile.model_validate(yaml.safe_load(text))
        except Exception as exc:  # noqa: BLE001 - report any parse failure
            errors.append(f"{path.name}: {exc}")
    return errors


async def fetch(
    url: str, subject: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    conn = await asyncpg.connect(to_asyncpg_dsn(url), statement_cache_size=0)
    try:
        await conn.execute("set default_transaction_read_only = on")
        chunks = await conn.fetch(
            "select id, concept_id, kind, heading, text, source from content_chunks "
            "where subject_id = $1 and source = 'admin' order by id",
            subject,
        )
        other = await conn.fetchval(
            "select count(*) from content_chunks where subject_id = $1 and source = 'llm'",
            subject,
        )
        qs = await conn.fetch(
            "select id, concept_id, type::text as type, difficulty, prompt, code, language, "
            "options, answer, explanation, rubric, misconception_tag, diagnoses_prereq, status "
            "from questions where subject_id = $1 and source = 'admin' order by id",
            subject,
        )
    finally:
        await conn.close()
    print(
        f"database: {len(chunks)} admin chunk(s), {len(qs)} admin question(s); "
        f"{other} LLM-proposal chunk(s) are not exported"
    )

    def row(r: asyncpg.Record) -> dict[str, Any]:
        d = dict(r)
        for k in ("options", "answer", "rubric"):
            if isinstance(d.get(k), str):
                d[k] = json.loads(d[k])
        return d

    return [row(r) for r in chunks], [row(r) for r in qs]


async def run(args: argparse.Namespace) -> int:
    from urllib.parse import urlparse

    url = Settings().database_url or ""
    host = urlparse(to_asyncpg_dsn(url)).hostname or ""
    if not url or "REPLACE_ME" in url:
        print("ERROR: DATABASE_URL is not set.")
        return 2
    if host not in LOCAL and not args.allow_remote:
        print(
            f"Refusing a non-local host '{host}' without --allow-remote (read-only either way)."
        )
        return 2
    chunks, questions = await fetch(url, args.subject)
    texts, changed, skipped = plan(args.subject, chunks, questions)
    for line in changed:
        print("  change:", line)
    for line in skipped:
        print("  skipped:", line)
    errors = check(texts)
    if errors:
        print("ERROR: the result would not validate; nothing written:")
        for e in errors:
            print("  ", e)
        return 1
    if not texts:
        print("git already matches the database: nothing to export.")
        return 0
    if not args.apply:
        print(f"dry run: {len(texts)} file(s) would be written; re-run with --apply.")
        return 0
    for path, text in texts.items():
        path.write_text(text, encoding="utf-8", newline="\n")
        print("wrote", path)
    print("Now run: validate_content.py --strict, seed_*, review `git diff`, commit.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--subject", default="dsa")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--allow-remote", action="store_true")
    return asyncio.run(run(p.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
