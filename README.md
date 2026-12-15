# Cognexa

**A knowledge-graph-grounded AI tutor for Data Structures & Algorithms.**

**Live:** web <https://cognexa-one.vercel.app> · API <https://cognexa-api-v4gm.onrender.com> (free tiers: the first request after a quiet spell can take about a minute).

A student asks *"why does my recursive function crash for big inputs?"* without ever saying "stack". Cognexa maps the question to a concept in a **prerequisite graph** (Neo4j), walks the graph to collect that concept's notes **plus its prerequisites**, and has an LLM answer using only that content. So the answer explains the **call stack** first, the real cause. The same graph powers a **rule-based adaptive recommender** that walks prerequisite edges backwards from a student's weak concepts to the first real gap.

Cognexa is the full product implementation of the B.Tech project *"Towards Agentic GraphRAG: A Knowledge-Graph-Grounded Tutoring System for Adaptive Computer Science Education"* (Team CSE27-125, Graphic Era Hill University). DSA is the first subject; every row carries a `subject_id`, so new subjects are content packs, not code changes.

| Tutor with "Why this answer?" | Progress dashboard | Knowledge map |
|---|---|---|
| ![Tutor answer with the Why panel](docs/screenshots/phase7/2-answer-why-panel-titanium-light.png) | ![Dashboard](docs/screenshots/phase10/dashboard-titanium-light.png) | ![Knowledge map](docs/screenshots/phase10/knowledge-map-titanium-light.png) |
| **GraphRAG vs plain RAG (admin)** | **Quiz feedback** | **Landing page** |
| ![Compare view](docs/screenshots/phase7/5-compare-titanium-light.png) | ![Quiz feedback](docs/screenshots/phase8/2-quiz-feedback-titanium-light.png) | ![Landing](docs/screenshots/phase4/landing-neon-noir.png) |

## Features

- **GraphRAG tutor:** LLM classifier with a hybrid fallback (Neo4j fulltext + embeddings, rank fusion) → prerequisite traversal personalised by mastery → token-budgeted context → streamed answer with concept citations and follow-ups. A **bounded agentic step** (at most two decisions) can ask a quick-check question before answering.
- **Explainability:** a live trace and a "Why this answer?" panel show the matched concepts, the exact graph edges that brought content in, the chunks used, and the model and tokens.
- **Plain-RAG baseline** over the same chunks, with a side-by-side compare view for reviewers and admins (and an optional student switch).
- **Quizzes:** six modes (concept, adaptive, diagnostic, review, pre/post-test) and five question types, auto-graded, with an LLM judge for short answers; misconception-aware feedback.
- **Mastery model** with prerequisite penalties and decay; **spaced review** (1 → 3 → 7 → 14 → 30 days).
- **Adaptive recommender** (rules R1-R5: root-cause repair, focused review, due review, forward progress, new learner) and a non-adaptive baseline for the study.
- **Progress dashboard, knowledge map** (Cytoscape DAG coloured by mastery), **notes** and AI **revision sheets**.
- **Admin console:** graph editor with cycle checks, LLM-proposed edges and document ingestion (PDF/Markdown) reviewed by a human, content and question editor, moderation queue, users, quotas and cost.
- **Evaluation:** RAGAs + custom metrics (prerequisite hit rate, concept accuracy, off-topic decline) on an 85-item test set, and a **user-study mode** (random assignment, matched pre/post-tests, anonymised export, analysis notebook). The study mode is built and tested, but **no user study was run** (future work).
- **Guardrails:** per-user daily quota, per-minute rate limit and global daily cap; response caching; prompt-injection defences with a 15-attack test suite; three accessible themes (Neon Noir, Titanium Dark, Titanium Light for projectors).

## Architecture

```mermaid
flowchart LR
  B["Browser<br/>Next.js on Vercel"] -->|"sign-in"| A[("Supabase Auth")]
  B -->|"JSON + SSE, Bearer JWT"| API["FastAPI on Render<br/>LLM provider layer + usage guard"]
  API --> N[("Neo4j AuraDB<br/>concept graph + chunks")]
  API --> P[("Supabase Postgres + pgvector<br/>users, quizzes, mastery, chat, usage")]
  API --> L["Groq (primary)<br/>Gemini (fallback + embeddings)"]
  GH["GitHub Actions<br/>CI + daily keep-alive"] --> API
```

The browser never talks to Neo4j or an LLM directly. Details, sequence diagrams, the data model and the design decisions: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tech stack

| Layer | Choice |
| --- | --- |
| Frontend | Next.js 16 (App Router) · TypeScript (strict) · Tailwind CSS 4 · shadcn/ui · TanStack Query · Recharts · Cytoscape.js |
| Backend | Python 3.12 · FastAPI · Pydantic v2 · SQLAlchemy 2 Core (async) + asyncpg · official neo4j driver · uv |
| Data | Neo4j 5 (AuraDB Free) · Postgres + pgvector (Supabase) |
| Auth / AI | Supabase Auth (email + Google) · Groq · Google Gemini (model ids from env vars) |
| Quality | ruff · mypy · pytest (588 tests) · Vitest (226) · Playwright (52 e2e, axe accessibility) · GitHub Actions |

## Quick start (local, no API keys needed)

**Prerequisites:** Docker, Node.js 22+, Python 3.12, [uv](https://docs.astral.sh/uv/).

All commands run from the repository root.

```bash
# 1. Neo4j (+ a plain Postgres used by the tests) and the local Supabase stack (auth, database, mail UI).
#    `supabase start` applies the SQL migrations and prints the local URL and keys.
docker compose up -d --wait
npx supabase start -x realtime,storage-api,imgproxy,studio,edge-runtime,logflare,vector,supavisor,postgres-meta
npx supabase status            # local API URL, anon key, service-role key

# 2. Environment files
cp apps/api/.env.example apps/api/.env
cp apps/web/.env.example apps/web/.env.local
```

Edit the two files for the local Supabase stack:

- `apps/api/.env`: `DATABASE_URL=postgresql+asyncpg://postgres:postgres@127.0.0.1:54322/postgres`, `SUPABASE_URL=http://127.0.0.1:54321`, `SUPABASE_SERVICE_ROLE_KEY=<service-role key from supabase status>`. `SUPABASE_JWKS_URL` can be left empty: it is derived from `SUPABASE_URL`.
- `apps/web/.env.local`: `NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321`, `NEXT_PUBLIC_SUPABASE_ANON_KEY=<anon key>`, `NEXT_PUBLIC_API_URL=http://localhost:8000`.

```bash
# 3. Check the variables (names and SET / MISSING / PLACEHOLDER only, never values), seed, run the API
uv run --project apps/api python scripts/check_env.py
uv run --project apps/api python scripts/seed_neo4j.py
uv run --project apps/api python scripts/seed_postgres.py
uv run --project apps/api python scripts/seed_vectors.py
cd apps/api && uv sync && uv run uvicorn app.main:app --reload --port 8000     # http://localhost:8000/docs

# 4. Web app, in a second terminal (from the repository root)
cd apps/web && npm install && npm run dev                                    # http://localhost:3000
```

With `LLM_PRIMARY_PROVIDER=fake` and `EMBEDDING_PROVIDER=fake` (the defaults in `.env.example`) everything works offline: retrieval, traces, quizzes and recommendations are real, and answers are assembled from the retrieved notes. Add Groq and Gemini keys for real model answers ([docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) §2). Sign-up confirmation e-mails appear in the Supabase mail UI at <http://127.0.0.1:54324>. The docker Postgres on port **5433** is used by the test suite (`TEST_DATABASE_URL`).

## Run fully offline with Ollama

The tutor can answer from a model on your own machine: no API keys, no rate limits, and no question leaves the computer.

1. Install [Ollama](https://ollama.com/download), start it, and pull a chat model and an embedding model. The embedding model must produce **768** numbers per text. The setup this was built and tried with:

   ```bash
   ollama pull qwen3:4b
   ollama pull nomic-embed-text
   ```

2. Add to `apps/api/.env`:

   ```bash
   OLLAMA_BASE_URL=http://127.0.0.1:11434   # 127.0.0.1 avoids a delay with "localhost" on Windows
   OLLAMA_CHAT_MODEL=qwen3:4b
   OLLAMA_EMBED_MODEL=nomic-embed-text
   LLM_PRIMARY_PROVIDER=ollama
   LLM_PRIMARY_MODEL=
   LLM_FALLBACK_PROVIDER=
   LLM_JUDGE_PROVIDER=ollama
   LLM_JUDGE_MODEL=
   EMBEDDING_PROVIDER=ollama
   EMBEDDING_MODEL=
   ```

3. Embed the course notes with that model, then check that a real call works:

   ```bash
   uv run --project apps/api python scripts/seed_vectors.py --embedding-provider ollama
   uv run --project apps/api python scripts/llm_smoke.py --only ollama
   ```

Instead of editing `LLM_*` and `EMBEDDING_*`, an admin can switch providers while the app is running under **Admin → AI providers**; the environment stays the default. Each embedding model keeps its own set of vectors, so switching back and forth never mixes them.

What to expect:

- **It is slow on a small GPU.** Loading the model the first time can take several minutes, and on a 4 GB card a full tutor answer from `qwen3:4b` took over six minutes in our test, mostly spent "thinking" before any text appears. A model without a thinking mode is much quicker. `OLLAMA_KEEP_ALIVE` controls how long a model stays loaded.
- **Small models are weaker** than the hosted ones, both at matching a question to concepts and at writing the answer.
- **It only works where the API can reach Ollama.** A deployed API (Render) cannot reach a model on your laptop; the admin page says so.

## Checks

```bash
cd apps/api && uv run ruff check . && uv run ruff format --check . && uv run mypy app && uv run pytest -q
cd apps/web && npm run lint && npm run typecheck && npm run test && npm run build && npm run check:bundle
cd apps/web && npx playwright test                                   # e2e (needs the local stack + API)
uv run --project apps/api python scripts/validate_graph.py           # concept graph is a valid DAG
uv run --project apps/api python scripts/validate_content.py --strict
```

CI runs all of these plus a container build and the full Playwright suite against a throwaway Supabase stack.

## Deployment

Free tiers only: Vercel (web), Render (API, Docker), Supabase (auth + Postgres), Neo4j AuraDB Free, Groq and Gemini free tiers, GitHub Actions keep-alive. The step-by-step runbook (accounts, environment variables, deploy order, seeding, first admin, smoke test, rollback, key rotation, free-tier limits) is [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

**Live app:** web <https://cognexa-one.vercel.app>, API <https://cognexa-api-v4gm.onrender.com> (free tiers, so the first request after a quiet spell is slow). Mobile Lighthouse performance is 71 to 84 (desktop 100); this is recorded as a known limit (LIM-015), not a bug under repair.

## Evaluation

85 test questions in five categories. The headline metric is the **prerequisite hit rate** on the 27 questions that describe a symptom without naming the prerequisite (did the retrieved context include the missing prerequisite?). The experiment matrix is retrieval-only RO-1 to RO-3 and, with an LLM, G-0 (closed book), G-1 (plain RAG), G-2 (the full system) and ablations G-3 to G-5, run on local `qwen2.5:3b` and on Gemini `gemini-3.6-flash` (all 85 items). Groq `gpt-oss-120b` ran only partially (free-tier daily limit) and takes part in no comparison ([docs/GROQ_BATCH.md](docs/GROQ_BATCH.md)).

**Results:** none are quoted here. Every number comes from a script run on real models, with raw files and a manifest under `evaluation/reports/`. The reports are generated by `evaluation/matrix_report.py` (local) and `evaluation/provider_report.py` (local vs Gemini, with the partial Groq column), and [evaluation/reports/LATEST.md](evaluation/reports/LATEST.md) points to both. The results pack for the paper, with 300 dpi figures and a list of the readings we do not have, is [docs/research/PART2_RESULTS_PACK.md](docs/research/PART2_RESULTS_PACK.md). The earlier run with deterministic fake models is a pipeline check only and is not a result. How to reproduce every reading: [docs/EVALUATION.md](docs/EVALUATION.md). **No user study was run** (future work); its kit and pre-registered analysis plan are in [docs/study/](docs/study/), prepared, not executed.

## Documentation

| Document | For |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | system, containers, GraphRAG sequence, recommender, data model, design decisions |
| [docs/API.md](docs/API.md) | conventions, error codes, SSE events, generated endpoint reference |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | production runbook |
| [docs/ADDING_A_SUBJECT.md](docs/ADDING_A_SUBJECT.md) | adding a subject pack (worked example: `data/subjects/_example/`) |
| [docs/EVALUATION.md](docs/EVALUATION.md) | how every evaluation reading is produced and reproduced |
| [docs/GROQ_BATCH.md](docs/GROQ_BATCH.md) | Groq token estimates and the daily-resume procedure |
| [docs/CONTENT_REVIEW.md](docs/CONTENT_REVIEW.md) | how the notes, questions, graph and gold labels were reviewed (AI review, then team sign-off) |
| [docs/CONTENT_EXPORT.md](docs/CONTENT_EXPORT.md) | writing admin content edits back to git |
| [docs/study/](docs/study/) | user-study kit (prepared, not executed; no study was run): information sheet, consent, recruitment, timeline, ethics note, analysis plan |
| [docs/research/PART2_RESULTS_PACK.md](docs/research/PART2_RESULTS_PACK.md) | results pack for the paper: tables, statistics, 300 dpi figures, readings we do not have |
| [docs/HANDOVER.md](docs/HANDOVER.md) | handover: what is done, what is not, how to run, verify and continue |
| [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) | 10-minute viva demo and examiner Q&A |
| [progressfile.md](progressfile.md) | phase tracker, traceability matrix, decisions, bug log, limitations, final summary |
| [CLAUDE.md](CLAUDE.md) | engineering rules |

## Repository layout

```
cognexa/
├── apps/
│   ├── api/                    FastAPI backend (Python 3.12, uv)
│   │   ├── app/                  auth, tutor, graph, recommender, quiz, mastery, llm (provider layer),
│   │   │                         usage, guardrails, cache, admin, content, study, db
│   │   ├── tests/                pytest suite
│   │   └── Dockerfile            API image (build context = repo root)
│   └── web/                    Next.js app (App Router, TypeScript, Tailwind)
│       ├── src/                  app/ (pages), components/, lib/
│       └── e2e/                  Playwright end-to-end tests
├── data/subjects/
│   ├── dsa/                    the DSA subject pack
│   │   ├── concepts.yaml         concept graph (nodes + prerequisite edges)
│   │   ├── content/              one note per concept
│   │   ├── questions/            quiz questions per concept
│   │   └── eval/                 85-item evaluation test set
│   └── _example/               demo subject pack (see docs/ADDING_A_SUBJECT.md)
├── supabase/
│   ├── migrations/             SQL migrations (also apply on plain Postgres + pgvector)
│   └── shim/                   test-only auth schema for plain Postgres
├── scripts/                    validate/seed graph and databases, env check, smoke tests,
│                               backup, admin promotion, evaluation runners
├── evaluation/                 experiment matrix, metrics, statistics, report generators,
│   └── reports/                  one folder per run (raw files + manifest.json); LATEST.md
├── docs/                       architecture, API, deployment, evaluation, handover, demo script
│   ├── research/               results pack and 300 dpi figures
│   ├── review/                 human spot-check sheet, graph proposals
│   └── study/                  user-study kit (prepared, not executed)
├── demo/                       demo seeding and recording helpers
├── .github/workflows/          ci.yml, eval.yml, keepalive.yml
├── docker-compose.yml          local Neo4j + Postgres (pgvector)
├── render.yaml                 Render deploy config for the API
├── CLAUDE.md                   engineering rules
└── progressfile.md             phase tracker, decisions, bug log, limitations
```

## Team

Ansh Karki (2318402) · Mayank Bhatt (2319093) · Divyanshi Kaushik (2318770) · Harshita Pant (2318850)
Guide: Mr. Akash Chauhan, Assistant Professor · Graphic Era Hill University, Dehradun · Team CSE27-125

## Licence

Released under the [MIT licence](LICENSE). Copyright (c) 2026 Cognexa team CSE27-125, Graphic Era Hill University.
