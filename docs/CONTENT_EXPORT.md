# Exporting admin content edits back to git

Chunk and question edits made in **Admin → Content** are stored in the databases with `source = 'admin'` and win over the files on re-seed (DEC-060). They are not in `data/subjects/`, so a fresh clone would lose them. `scripts/export_admin_content.py` writes them back (LIM-039).

```bash
# 1. dry run: reads the database (read-only) and lists every difference
uv run --project apps/api python scripts/export_admin_content.py
# 2. write the changes into data/subjects/dsa/content/*.md and questions/*.yaml
uv run --project apps/api python scripts/export_admin_content.py --apply
# production: COGNEXA_ENV_FILE=apps/api/.env.production and add --allow-remote
# 3. check, review and commit
uv run --project apps/api python scripts/validate_content.py --strict
git diff data/subjects
```

What it does:
- Rewrites only the edited section of a note (matched by chunk kind) or only the edited question block. Frontmatter, `ai_review` records and all other text stay as they are.
- Refuses to write anything that does not pass the content models (`parse_note`, `QuestionFile`).
- Never touches the database; the connection is opened read-only.

What it does not export (it lists them as "skipped"):
- Approved LLM-proposal chunks (`source = 'llm'`): they are new sections the 10-section note template has no slot for. Decide per chunk whether to fold the text into a note by hand.
- Questions an admin deactivated: the files have no status field.
- A chunk's `reviewed` flag: `reviewed: true` in a note is human sign-off and is set only in the file, by the team.
- The graph: use Admin → Graph editor → Export concepts.yaml, then `scripts/validate_graph.py`.

After exporting, re-seed (`seed_postgres.py`) so `source` stays consistent; rows that now equal the files can stay `admin`, they simply win on seed with identical text.
