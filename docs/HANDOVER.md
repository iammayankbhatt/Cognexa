# Cognexa handover

**Date:** 2026-12-14. **For:** whoever runs, assesses or continues Cognexa after the B.Tech project (team CSE27-125). Read this first, then `README.md`, then `progressfile.md` ("Finish Mode State" and §9 Known Limitations) for the detail.

## 1. What Cognexa is

A knowledge-graph-grounded AI tutor for Data Structures & Algorithms. A student's question is mapped to a concept in a prerequisite graph (Neo4j). The graph is walked to pull in prerequisite and related content, and the model answers from that content only. The same graph drives a rule-based recommender that suggests what to study next. Every row carries `subject_id`, so other subjects can be added as content packs (`docs/ADDING_A_SUBJECT.md`).

## 2. State at handover

| Area | State | Where to look |
|---|---|---|
| Product | Complete and live | Web https://cognexa-one.vercel.app, API https://cognexa-api-v4gm.onrender.com (free tiers: the first request after a quiet spell can take about a minute) |
| Deployment | Vercel (web), Render (API, Docker), Supabase (auth + Postgres + pgvector), Neo4j AuraDB Free; daily keep-alive in GitHub Actions | `docs/DEPLOYMENT.md`, progressfile "F4 deployment log" |
| Content | 69 concepts, 690 chunks, 592 questions; AI-reviewed, then signed off by the team without a recorded per-item check (DEC-094) | `docs/CONTENT_REVIEW.md` |
| Evaluation | Real runs on local qwen2.5:3b and Gemini 3.6 flash, all 85 test items; Groq partial (in no comparison) | `evaluation/reports/LATEST.md` |
| Results pack for the paper | Tables, paired statistics, judged metrics, ablations, spend, 300 dpi figures, readings we do not have | `docs/research/PART2_RESULTS_PACK.md`, `docs/research/figures/` |
| User study | **Not run** (owner decision, DEC-100); the kit is prepared, not executed | `docs/study/` |
| Tests and CI | Backend pytest, ruff, mypy; frontend lint, typecheck, Vitest, build; Playwright e2e; all green on `main` | `.github/workflows/ci.yml` |

## 3. Decisions that shape what you can claim

These are recorded in `progressfile.md` §8 (DEC-100 and the ones it cites).

- **No user study.** There is no evidence on learning gains or on the recommender's effect on students. Say "built and ready, future work"; never quote a learning-gain number.
- **Groq is partial.** What ran is listed in the results pack. Its column takes part in no comparison and no statistic. Gemini 3.6 flash is the hosted-model column.
- **F2 token optimisation is provisional.** The flags were accepted on a qwen2.5:3b before/after (30 items). There is no Groq before/after because the Groq F2 baseline was not run.
- **Second subject** (LIM-045): future work, no build. **Mobile Lighthouse** (LIM-057): a known limit.
- **Content review** is "AI-reviewed, team-signed-off", not "expert-reviewed". Gold labels were checked by a second LLM pass, not by humans.

## 4. Research integrity (binding, CLAUDE.md §10)

Every number in a report, paper or slide must come from a script in this repository, run on real providers, with raw per-item output under `evaluation/reports/<run-id>/raw/` and a `manifest.json`. Fake-provider output is a pipeline check only. Partial or failed runs are reported as partial or failed and kept on record (for example the failed Gemini judge runs of BUG-081). To regenerate the reports and figures from the committed raw files (no model calls):

```bash
uv run --project apps/api --group eval python evaluation/matrix_report.py --out evaluation/reports/20261213-final   # local report
uv run --project apps/api --group eval python evaluation/provider_report.py        # providers report, results pack, figures, LATEST.md block
uv run --project apps/api --group eval python evaluation/error_analysis.py         # error analysis
```

How every reading is produced and reproduced: `docs/EVALUATION.md`. Gemini spend is estimated from provider-reported tokens at the price recorded in the plan files; see the "Gemini spend per step" table in the results pack. It is not an invoice.

## 5. Run and verify

The commands are in `CLAUDE.md` §5 and `README.md`. In short:

```bash
docker compose up -d                                   # local Neo4j + Postgres (tests)
cd apps/api && uv sync && uv run uvicorn app.main:app --reload --port 8000
cd apps/web && npm install && npm run dev
# before every commit (what CI runs):
cd apps/api && uv run ruff check . ../../evaluation && uv run ruff format --check . ../../evaluation && uv run mypy app && uv run pytest -q
cd apps/web && npm run lint && npm run typecheck && npm run test && npm run build
```

Run CI's exact commands. The `../../evaluation` part matters: BUG-082 came from leaving it out.

## 6. Secrets and accounts

No secret is in git (history scanned on 2026-12-14). Every variable name is in `apps/api/.env.example` and `apps/web/.env.example`, with comments; `uv run --project apps/api python scripts/check_env.py` shows which are set without printing values. Production values live only in the Render, Vercel and Supabase dashboards and in the owner's gitignored `apps/api/.env.production`. The Supabase service-role key exists only in the backend. If the project changes hands, rotate the Groq, Gemini, Supabase service-role, Neo4j and Google OAuth credentials, and move the dashboards to the new owner.

## 7. Open items for the owner

1. ~~Quota-message check~~ done by the user, passed (2026-12-14).
2. **Backups**: the first production backup was taken on 2026-12-14 (JSONL format, because `pg_dump` 17+ was not installed; folder `backups/cognexa-20261214-093905/`, gitignored). It contains users' e-mail addresses and chat text, so keep it private and never commit it. Keep the recurring schedule (before a demo or migration, weekly while students use the app; `docs/DEPLOYMENT.md` §10) and install `pg_dump` 17+ for a restorable `postgres.dump`.
3. **Human spot-check** (open): `docs/review/HUMAN_SPOTCHECK.md` is not ticked. The team should fill it in with names and dates; then questions, edges and labels can be recorded as human-reviewed. Until then the 69 notes are `reviewed: true` only on the owner's statement (DEC-094) and everything else is AI-reviewed.
4. **Demo video**: the owner records it (DEC-100). `docs/DEMO_SCRIPT.md` has the script and the answers to likely questions.
5. **Optional:** confirm in Vercel → Settings → Git that only `main` deploys (LIM-035); look at the Mermaid diagrams on GitHub (they pass mermaid's parser).
6. **Tag v1.0**: created by Claude on the owner's explicit one-off authorisation (2026-12-14); the SHA is shown by `git show v1.0` (it cannot be written inside the commit it points to).

## 8. Future work

- Run the user study with the kit in `docs/study/` (pre-registered plan; about 64 completers per group for a medium effect at 80 % power).
- Finish the Groq batch, including the F2 baseline, to confirm the token optimisation on a hosted model.
- A second subject (generalise prompt wording, the subject picker and the onboarding diagnostic; LIM-045).
- Human gold labels and a human grading sample, to replace the LLM-vs-LLM checks.
- Mobile performance (LIM-057), the quick-check gate (LIM-050b), the dead embedding columns (LIM-048).
- From the report §1.7: an ML mastery model and diagram parsing.
