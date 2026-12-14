# Cognexa — Finish Plan (Phase II: finish as soon as possible)

> **Scope change, 2026-12-14 (DEC-100, the owner's decision):** no user study (the study launch, F7, the ethics request, recruitment and the DEC-089 Groq gate are dropped; the study kit stays as "prepared, not executed"); Groq stays partial and F5 is closed; the second subject (LIM-045) is future work; mobile Lighthouse is a known limit (LIM-057); the owner records the demo video. The plan below is kept as written; progressfile.md "Finish Mode State" shows what was done.

Put this file in the repo as `docs/FINISH_PLAN.md` and commit it. Then run the prompts below **in order, top to bottom**, each in a **fresh Claude Code session** opened in the repo root. Each prompt is one phase. A phase may take several sessions. If a session ends early, start a new one with the **Resume prompt** at the bottom. Run only one Claude Code session at a time, because everything is committed on `main`.

| # | Phase | Needs you for |
|---|---|---|
| F0 | Kickoff: rules, plan, state tracking | nothing |
| F1 | Local LLM (Ollama) + provider toggle | installing Ollama and pulling models |
| F2 | Token optimisation, measured before/after | API keys in `apps/api/.env` |
| F3 | AI-assisted content review + label check | a 30-minute human spot-check at the end |
| F4 | Deployment | account logins, dashboard clicks, pasting keys into env files |
| F5 | Real-model evaluation (all research readings) | leaving the laptop running for long runs |
| F6 | Remaining tasks, live checks, user-study kit and launch | licence choice; recruiting participants |
| F7 | User-study analysis | running the study with real students |
| F8 | Results pack for research paper Part 2 | nothing |
| F9 | Final completion audit and handover | tagging v1.0 |

Why this order:
- F1 comes before F5, so the local model is part of the evaluation.
- F2 puts each optimisation behind a flag, so F5 can measure both versions.
- F3 comes before F4 and F5, so production and the evaluation both use reviewed content and checked gold labels.
- F4 comes before F5, because the user study needs the live site and recruitment can start while F5 runs on the laptop.

## Revised order (DEC-089, 2026-12-12)

This overrides the table above wherever they differ. Groq's free tier (200K tokens a day for `openai/gpt-oss-120b`) is the bottleneck, and F3 changes the content that every measurement depends on. So all Groq measurements move into one batch on a frozen, tagged version:

1. **F2**, finished with offline evaluation (`scripts/offline_eval.py`) and local qwen2.5:3b only. Flags that pass are **accepted provisionally** and switched on by default, pending Groq confirmation. The stopped Groq baseline (10 of 30 items) is kept as a partial run.
2. **F3**, **F4** and **F6**, except F6's study launch (step 5's "switch the live app into study mode" and the recruitment message).
3. **Freeze**: the human tags the commit that every Groq number is measured from. Claude prints the command and never tags (CLAUDE.md §9).
4. **Groq batch** on the tagged version: the F2 baseline (flags off) and final configuration (30-item sample), then F5's G-2, G-1 and G-0 on Groq (85 items). If the Groq final falls more than 2 points below the Groq baseline, the riskiest flag is switched off in the run configuration and only the affected calls re-run (replay cache); every attempt is reported. The rest of F5 needs no Groq and can run alongside (retrieval-only, Gemini and Ollama generator runs, injection suite, grading agreement). The ablations G-3, G-4, G-5 and the repeats of G-1 and G-2 run on qwen2.5:3b (a logged deviation) and on Groq only after the study, if the quota allows.
5. **Study launch** (the rest of F6) only after the batch has finished, so the live app and the batch never share Groq's daily quota. Then F7, F8, F9.

The estimate for the batch (about 1.5M Groq tokens, about 8 days) is in progressfile.md, Finish Mode State, "Freeze and Groq batch".

Start these early, alongside the code phases: create every account and API key (needed from F2), install Ollama (F1), and begin recruiting study participants during F3. The study is the longest step.

## The project is complete when

- [ ] Ollama works as a selectable provider beside Groq and Gemini, locally, with the admin toggle.
- [ ] Token optimisations are in, each measured before and after on real models.
- [ ] All notes, questions, graph edges and gold labels are AI-reviewed, fixed and recorded, and the human spot-check is done.
- [ ] The app is live on Vercel + Render + Supabase + AuraDB, with email and Google sign-in working for outside users, and the live smoke test passes.
- [ ] Every research reading in F5 exists from real runs, with raw logs, manifests, statistics and figures.
- [ ] The user study has run with real participants and is analysed, or its real status and n are documented.
- [ ] Every LIM-* item and every "Human Action Needed" item is closed or documented with a reason.
- [ ] LICENSE added; README, ARCHITECTURE, DEPLOYMENT, EVALUATION, DEMO_SCRIPT, CONTENT_REVIEW and HANDOVER docs are current.
- [ ] CI is green, the results pack for Part 2 exists, and v1.0 is tagged.

---

## F0 — Kickoff prompt

```
FINISH MODE — read CLAUDE.md, progressfile.md (Autopilot State, Human Action Needed, Known Limitations) and docs/FINISH_PLAN.md before doing anything.

Context: Phase I of the B.Tech project is complete and assessed. Our mentor asked us to finish the whole project, and we want it fully finished as soon as possible (the college's Phase II deadline is May 2027, but don't plan around it). Keep phases moving: don't wait on me for anything you can do now, batch the questions you need answered, and while a long evaluation run is going, work on another phase's tasks that don't depend on it. The scope is: (1) a toggle to use a local LLM (Ollama) alongside Groq and Gemini, (2) token-usage optimisation, (3) review of all content that was waiting for human review, (4) real readings for research: GraphRAG vs plain RAG, with and without an LLM, across providers, (5) deployment, (6) every other pending item. docs/FINISH_PLAN.md lists phases F1–F9 and a "project is complete when" checklist; this session is F0 only.

Do this:
1. Add a "Finish Mode State" section near the top of progressfile.md (below Autopilot State) with one checkbox list per phase F1–F9 plus the "project is complete when" checklist, copied from docs/FINISH_PLAN.md, and a "Current phase" line.
2. Add these rules to CLAUDE.md as a new section "Research integrity (Finish Mode)", and log the decision in progressfile.md:
   - Every number that may appear in the report, the paper or a slide must come from a script in this repo, run against real providers, and its raw per-item output must be saved under evaluation/reports/<run-id>/raw/. Never type, estimate, round up or "fill in" a result. If a run fails or is partial, report it as failed or partial.
   - Every run writes a manifest.json: git SHA, date, provider and exact model ID for every role (classifier, generator, judge, embeddings), temperature, seed, max tokens, retrieval mode, every feature flag, item count, and how many items failed.
   - Never re-run only the items that "look bad". If anything is re-run, keep every run and report all of them.
   - Results from the fake/mock provider are pipeline checks only. They never go into a results table.
   - Content checked by Claude is recorded as AI-reviewed, never as human-reviewed. `reviewed: true` stays reserved for human sign-off.
   - The user study uses real participants only. Never generate, simulate or "augment" participant data. Test fixtures for the analysis code live under tests/ and are labelled synthetic.
3. Check the environment and record it in progressfile.md: OS, CPU, RAM, GPU/VRAM, free disk, Docker state, Node/uv/Python versions, whether `ollama` is installed (`ollama --version`, `ollama list`), and `scripts/check_env.py` output (SET/MISSING/PLACEHOLDER only, never values). From RAM/VRAM, recommend which local models are realistic (a chat model for answers and JSON classification, plus `nomic-embed-text` for embeddings), but don't pull anything.
4. List every item still open from progressfile.md "Human Action Needed", "Known Limitations" (LIM-*) and the Phase-0 checklist, sorted into: done-by-Claude in F1–F9 (name the phase), needs-human, or won't-do (with a reason). Write it into the Finish Mode State section.
5. Commit: `docs(finish): F0 kickoff, integrity rules and finish plan`, push to main (DEC-019 autopilot rule applies to Finish Mode), and print what I must do before F1 (e.g. install Ollama, pull the recommended models).

Do not change application code in F0.
```

---

## F1 — Local LLM (Ollama) and provider toggle

```
FINISH MODE — Phase F1. Read CLAUDE.md, progressfile.md (Finish Mode State) and docs/FINISH_PLAN.md first.

Goal: run Cognexa fully on a local model through Ollama, as a third provider beside Groq and Gemini, with an admin toggle to choose providers at runtime.

Before writing code: check the installed Ollama version and its current API docs (OpenAI-compatible /v1/chat/completions, native /api/chat, /api/embed, JSON output via `format`/response_format, streaming, token counts in the response). Record the version and the endpoints you used in progressfile.md. Don't rely on memory for API details (CLAUDE.md rule 9).

Build:
1. `app/llm/ollama.py`: an OllamaProvider that implements the same interface as groq.py/gemini.py (complete, stream, structured JSON, embed). Base URL from env `OLLAMA_BASE_URL` (default http://localhost:11434). Model IDs only from env (`OLLAMA_CHAT_MODEL`, `OLLAMA_EMBED_MODEL`), never hardcoded. Longer timeouts for local generation, configurable. Token usage read from the response (prompt_eval_count / eval_count or the OpenAI-style usage block). Zero notional cost in pricing.py. A health check that reports "not reachable" cleanly.
2. Registry and router: `ollama` becomes a valid value for LLM_PRIMARY_PROVIDER, LLM_FALLBACK_PROVIDER, the judge role and EMBEDDING_PROVIDER. Fallback order still works when one provider is down (circuit breaker included).
3. Embeddings must never mix models. Store vectors per embedding model (e.g. an `embedding_model` column plus a filter, or one table/index per model, via a new Supabase migration that also runs on plain Postgres in CI). seed_vectors.py takes `--embedding-provider` and fills that model's space. Plain RAG queries only the space of the active embedding model, and fails with a clear message if that space is empty. Keep 768 dimensions; if a chosen model can't output 768, stop and tell me.
4. Runtime toggle: a small `app_settings` table (migration) and an admin page "AI providers" where an admin chooses the provider and model for each role (chat primary, chat fallback, judge, embeddings) from the providers that are configured and reachable. Changes are audit-logged, take effect on the next request, and are part of every cache key (provider + model), so a cached Groq answer is never served as an Ollama answer. Env values stay the defaults. Show a clear reason when Ollama is unavailable (for example in production on Render, which can't reach a laptop).
5. The evaluation harness (and only it) can override provider and model per run via CLI flags. Students can't choose providers.
6. The "Why this answer?" trace and the usage log show provider + model for every call. Add a small "Local model" badge in the tutor when the active chat provider is Ollama.
7. Update .env.example, check_env.py, llm_smoke.py (one real call per configured provider, including an Ollama chat, an Ollama JSON classification and an Ollama embedding), README ("Run fully offline with Ollama") and docs/ARCHITECTURE.md.

Tests: unit tests with mocked HTTP for the provider (success, timeout, malformed JSON, streaming), router fallback tests with ollama in each position, migration tests, an admin toggle API test and a frontend test for the settings page. Then run it for real: switch to Ollama in the admin page, ask the tutor the canonical recursion question and confirm the trace shows Ollama, run llm_smoke.py and paste its output (ok/failed lines only) into the session log.

Definition of Done and Standard Wrap-up from CLAUDE.md apply. Commit per logical step, push at the end of the phase, update Finish Mode State. If Ollama isn't installed or the models aren't pulled, build and test everything with mocks, then stop and tell me the exact commands to run.
```

---

## F2 — Token optimisation, measured before and after

```
FINISH MODE — Phase F2. Read CLAUDE.md, progressfile.md (Finish Mode State) and docs/FINISH_PLAN.md first.

Goal: cut tokens per tutoring turn without losing retrieval quality, and prove it with real measurements. Every optimisation goes behind its own config flag (default ON once accepted), so F5 can measure the system with each one on and off.

1. Measure honestly first. Add per-call token accounting that stores provider-reported prompt and completion tokens (ground truth) beside the current 4-chars-per-token estimate, per call role (classifier, controller, answer, judge). Add a calibrated estimator per provider for budgeting (fit chars-per-token from logged calls), and document how it was fitted.
2. Write scripts/token_profile.py: runs a fixed sample of the 85-item test set (stratified by category; default 30 items, `--all` for 85) through GraphRAG with a chosen provider and a chosen flag set. Saves raw per-call JSONL (tokens, latency, concepts, retrieved chunk ids) plus a manifest, under evaluation/reports/<run-id>/. Supports --resume and rate-limit throttling.
3. Record the BASELINE run (all flags off) on the primary provider before changing anything.
4. Implement, each behind a flag, one commit each:
   a. `OPT_CATALOGUE_SHORTLIST`: run the existing full-text + vector search first and send only the top-K candidate concepts (K configurable, default 12) to the classifier instead of all 69. Log shortlist recall: how often the gold concept is in the shortlist.
   b. `OPT_SKIP_CLASSIFIER_WHEN_CONFIDENT`: skip the LLM classifier when the hybrid ranking is decisive (top score and margin thresholds, tuned on a dev split of the test set, never on the items used for reporting; record the split).
   c. `OPT_INTENT_BUDGET`: context budget by intent (e.g. definition/explain smaller, debug/compare larger), configurable table.
   d. `OPT_HISTORY_COMPACT`: replace raw older turns with a short running summary, or cut them, beyond the last 2 turns.
   e. `OPT_PROMPT_TRIM`: remove repeated instructions and shorten system prompts without changing behaviour (snapshot-test the prompts).
   f. Provider prompt caching only if the provider's current docs say it applies to the model in use; put static text first. Verify from docs, don't assume.
5. After each optimisation, re-run token_profile.py with the same items and provider. Accept an optimisation only if concept accuracy@1 and prerequisite hit rate on those items stay within a stated tolerance of the baseline (default: no more than 2 percentage points lower). Record rejected ones too, with their numbers.
6. Write evaluation/reports/<date>-token-optimisation/summary.md: a table of input/output tokens per turn (mean, median, p95), latency and quality per configuration, every number pointing to its raw file. Add the final accepted defaults to .env.example and docs/ARCHITECTURE.md.

Do this on the primary hosted provider and repeat the baseline vs final comparison on Ollama if it's installed. If no real keys are present, build and unit-test everything, then stop and tell me which keys to add. Definition of Done and Standard Wrap-up apply.
```

> **Changed by DEC-087 and DEC-089:** F2 is decided offline and on local qwen2.5:3b, with flags accepted provisionally. The Groq baseline and final configuration run in the Groq batch after the freeze (see "Revised order").

---

## F3 — AI-assisted content review and gold-label check

```
FINISH MODE — Phase F3. Read CLAUDE.md, progressfile.md (Finish Mode State) and docs/FINISH_PLAN.md first.

Goal: review every piece of content that was waiting for human review, fix what's wrong, and record honestly that the review was done by an AI, with a small human spot-check at the end.

Recording format (decide first, log the decision):
- Add an `ai_review` block to each note's frontmatter: `{status: passed|fixed|flagged, reviewer: "Claude Code (<exact model id>)", date, checks: [...], issues_fixed: N, open_flags: [...]}`. Do the same per question file. Leave `reviewed: false` untouched; it means human sign-off, which comes from the spot-check below. Update validate_content.py, the review checklist script and progressfile.md §12 for the new fields.

1. Notes (69): for each note check factual accuracy against standard DSA knowledge (CLRS, Sedgewick: the sources listed in its frontmatter), complexity claims, that every code snippet runs and matches its claimed output (run_content_snippets.py), that "Builds on"/"Leads to" match concepts.yaml, that common mistakes are real, clarity for a second-year student, and the 10-section template. Fix clear errors directly. Anything you're not sure of goes in `open_flags` with a one-line reason, not a guess.
2. Questions (552 + study forms): exactly one correct option for single-choice items, a correct answer key (execute code-output items), distractor diagnosis tags that point at real prerequisites, a sensible difficulty, no duplicates, and no study-form overlap (pretest_A vs posttest_B). Fix clear errors and flag the rest.
3. Graph (concepts.yaml): judge every PREREQUISITE_OF edge as necessary / not necessary, and list missing edges, each with a one-line rationale. Don't apply graph changes automatically: write them as admin proposals (the existing LLM-proposal flow) or into docs/review/graph_proposals.md for me to approve. Also settle item 32 (the five removed related links). validate_graph.py must still pass.
4. Pending content item 33: write 2 more practice questions for each of the 20 study-form concepts, following the existing schema, marked as AI-written in `ai_review`.
5. Gold labels, the independent check: in a SEPARATE sub-agent or session that has not seen concepts.yaml edges or the existing gold labels, give an annotator only the concept list (ids + one-line descriptions) and the question text of all 85 test items, and ask for gold concepts and gold prerequisites. Compare with the existing labels: per-item agreement and Cohen's kappa (overall and for the 27 unnamed_prerequisite items). Adjudicate disagreements with a written reason per item, update testset.jsonl only where the adjudication supports it, and keep the original file as testset.v1.jsonl. Record the annotator as an LLM in the report: it's a consistency check, not a human annotation.
6. Human spot-check kit: generate docs/review/HUMAN_SPOTCHECK.md with a random, seeded sample (10 notes, 50 questions, 15 graph edges, the 27 unnamed-prerequisite gold labels) and a tick-box sheet (agree / disagree + comment). When I tell you the team finished it, set `reviewed: true` only on the items a human ticked, record agreement rates, and fix anything they disagreed with.
7. Write docs/CONTENT_REVIEW.md: method, counts of issues found and fixed by type, open flags, the kappa results, the spot-check results, and limits (an AI reviewed this; a human checked a sample).
8. Re-validate (validate_content.py --strict, validate_graph.py, snippet runner), re-seed local Neo4j, Postgres and vectors, run the test suites.

Work cluster by cluster (11, 5, 9, 8, 7, 13, 10, 6 concepts), commit after each cluster, and keep Finish Mode State current so a new session can resume. Definition of Done and Standard Wrap-up apply.
```

---

## F4 — Deployment

```
FINISH MODE — Phase F4. Read CLAUDE.md, progressfile.md (Finish Mode State, Human Action Needed) and docs/DEPLOYMENT.md first.

Goal: deploy Cognexa to Supabase (cognexa-prod), Neo4j AuraDB Free, Render (API) and Vercel (web), and verify it live. Follow docs/DEPLOYMENT.md exactly and update it wherever reality differs.

Rules: never ask me to paste a secret into the chat. When a value is needed, tell me which file and variable to fill (apps/api/.env.production, Vercel or Render dashboard), wait, then confirm with check_env.py (SET/MISSING/PLACEHOLDER only). For anything that needs my login or a dashboard click, give me numbered steps with exact menu names, then wait for me to say "done". Ask before any destructive or remote-write command and show it first.

Steps:
1. Pre-flight: CI green on main; check_env.py for both env files; the F1 migrations exist; `supabase db push --dry-run` against cognexa-prod (after I run `npx supabase login` and you link the project) shows only expected migrations. Then push.
2. Seed production (COGNEXA_ENV_FILE=apps/api/.env.production): seed_neo4j, seed_postgres, seed_vectors with --allow-remote, using the production embedding model and the content as reviewed in F3. Never scripts/migrate.py on Supabase.
3. Render: guide me through New → Blueprint, then verify /health and /health/deep and read the start-up logs. Production providers are Groq + Gemini; Ollama must show as unavailable with its reason, not crash.
4. Vercel: guide me through import, root apps/web, the three NEXT_PUBLIC_* variables, production branch main only. Verify the build.
5. Supabase auth: Site URL, redirect URLs, Google provider + Google Cloud OAuth origins and redirect URI, custom SMTP (Brevo/Resend/Gmail app password), Cognexa-branded email templates. Then ALLOWED_ORIGINS on Render.
6. First admin: I sign up on the live site, you run promote_admin.py --allow-remote.
7. Keep-alive: I add the GitHub variable API_URL; we run the workflow once.
8. Live verification: prod_smoke.py; the manual checklist in docs/DEPLOYMENT.md §4; email sign-up from an address outside our org, password reset, Google login landing on onboarding, the quota message, a real tutor answer with the trace, a quiz, the dashboard. Run Lighthouse (mobile + desktop) on the main live pages and save the reports under docs/lighthouse/. Fix what fails.
9. Record the live URLs in README.md and progressfile.md, set up the backup script schedule if docs/DEPLOYMENT.md §10 says so, update Human Action Needed, commit and push. Tell me the live URL so we can start recruiting study participants.
```

---

## F5 — Real-model evaluation (all research readings)

```
FINISH MODE — Phase F5. Read CLAUDE.md (Research integrity section), progressfile.md (Finish Mode State) and docs/FINISH_PLAN.md first.

Goal: produce every reading the research needs, from real models, with raw logs and a manifest for every run.

0. Pre-flight: check_env.py shows real keys; llm_smoke.py is ok for every provider in use; vectors were re-seeded with the real embedding model after F3; F2 flags are known. Freeze the configuration: write evaluation/configs/*.yaml for each run below and commit them BEFORE running.

1. Experiment matrix (all on the 85-item test set unless stated; caching OFF):
   Retrieval-only readings (no LLM anywhere):
   - RO-1 Plain RAG retrieval (vector top-k).
   - RO-2 GraphRAG retrieval with the non-LLM hybrid classifier (full-text + vector + RRF) and graph traversal.
   - RO-3 RO-2 without traversal (matched concepts only): shows what traversal adds.
   Metrics: prerequisite hit rate (PHR), concept accuracy@1/@3, context precision/recall against gold concepts, off-topic detection, retrieved tokens.
   With an LLM:
   - G-0 LLM only, no retrieval (closed book).
   - G-1 Plain RAG + LLM.
   - G-2 GraphRAG + LLM, the full system (LLM classifier, traversal, agentic step, accepted F2 optimisations).
   - G-3 G-2 with the hybrid (non-LLM) classifier instead of the LLM classifier.
   - G-4 G-2 without the agentic step.
   - G-5 G-2 with all F2 optimisations OFF (token ablation).
   Providers: run G-0, G-1 and G-2 on each available generator (Groq model, Gemini model, Ollama local model). Run G-3, G-4 and G-5 on the primary provider. The judge model must differ from the generator being judged; record which judge scored which run.
   Metrics: PHR, concept accuracy@1/@3, off-topic refusal accuracy, RAGAs faithfulness, answer relevancy, context precision and context recall, answer correctness against the reference answer (LLM judge with a fixed rubric, plus a lexical metric only if already installed), latency p50/p95, tokens per turn (input/output by call role), notional cost, failure and fallback counts.
   Classifier readings: LLM classifier vs hybrid classifier accuracy per provider.
   Repeats: run G-1 and G-2 three times on the primary provider (different seeds, or temperature 0 if seeds aren't supported) and report the spread.

2. Other real-model checks: the 15 prompt-injection attacks (pass/fail each, per provider), short-answer grading agreement (the LLM grader vs the answer key on all short-answer questions; report agreement and kappa), and the Phase 6 smoke run on real models.

3. Running: --resume per item, throttling for free-tier limits, a raw JSONL line per item per call (prompt hash, retrieved chunk ids, tokens, latency, provider, model, output text), and a manifest per run. Use Ollama for the large runs where hosted limits are tight. If a provider's daily limit stops a run, resume the next day; don't shrink the item set silently. If you must use a subset, say so in the manifest and the report.

4. Statistics (evaluation/stats.py): paired comparisons G-2 vs G-1, G-2 vs G-0, RO-2 vs RO-1, G-2 vs G-3, G-4 and G-5. Wilcoxon signed-rank with rank-biserial effect size, bootstrap 95% CIs, Holm correction across the family of comparisons. Per category and overall, with the 27 unnamed_prerequisite items as the headline set. Report non-significant and negative results exactly as they come out.

5. Report: evaluation/reports/<date>-real/README.md with the experiment table, every results table, figures as PNG (matplotlib: grouped bars per condition, PHR by category, tokens per turn, latency) and a "Threats to validity" section (same-team graph and labels, the LLM annotator, judge bias, small n, free-tier models, one subject). Every number in the README must be generated from results.json by report.py, never typed by hand. Add evaluation/reports/LATEST.md pointing to it.

6. Delete evaluation/reports/fake-offline-full from any place that could be mistaken for results (keep it labelled as a pipeline check), and make the docs point to the real report.

Evaluation runs locally against the laptop's own stack, never against the production databases. If a run cannot be completed (keys missing, provider down, laptop too slow for a model), stop that run, write its status in the report as not run, with the reason, and tell me. Definition of Done and Standard Wrap-up apply; commit configs, raw data (unless it exceeds 50 MB, then store it compressed and say where) and reports.
```

> **Changed by DEC-089:** F5 runs after the freeze. Its Groq runs (G-0, G-1, G-2) are part of the Groq batch; G-3, G-4, G-5 and the repeats run on qwen2.5:3b, and on Groq only after the study if the quota allows. Every condition uses the evaluation learner rule (DEC-085) and reports off-topic refusal accuracy with the BUG-066 override counts.

---

## F6 — Remaining tasks, live checks, user-study kit and launch

```
FINISH MODE — Phase F6. Read CLAUDE.md, progressfile.md (Finish Mode State, Known Limitations, Human Action Needed) and docs/FINISH_PLAN.md first.

Goal: close every remaining open item, or document why it stays open.

1. Work through the list made in F0 (every needs-Claude item that F1–F5 did not close). At minimum:
   - LICENSE: ask me which licence the team chose, add it and update the README.
   - Copy any admin-console content edits made in production back into git (item 29), via a script that exports approved changes to the YAML/Markdown sources.
   - Mermaid diagrams render on GitHub; fix any that don't.
   - Mobile Lighthouse on the live site: raise performance where it's under 90 if possible without breaking design rules; record before/after scores.
   - LIM-045 (second subject): generalise prompt wording, add a subject picker and generalise the diagnostic cluster list, if it fits in reasonable time; otherwise document it as future work. Use the existing Number Systems pack to prove it.
   - Any other LIM-* item marked "Claude" in F0.
2. User-study kit (docs/study/): participant information sheet and consent form, a recruitment message for WhatsApp/email, eligibility rules, the study timeline (pre-test → randomised group → learning period → post-test), an admin guide for running it in the deployed app, a data-handling note (anonymised export), and a dry run of the full flow on the live site with two test accounts we then delete. Pre-register the exclusion rules and the analysis plan in docs/study/ BEFORE any participant data exists. Check that study_analysis.ipynb runs end to end on a clearly labelled synthetic fixture under tests/ (never on made-up "results").
3. Ethics: if the university needs approval for a student study, draft the request for our guide to sign.
4. Docs: README (features, live URLs, offline mode, how to reproduce the evaluation), docs/ARCHITECTURE.md, docs/DEPLOYMENT.md, new docs/EVALUATION.md (how every reading in F5 is produced and reproduced), docs/DEMO_SCRIPT.md updated for real models. Regenerate the demo video if the pipeline still works.
5. Final verification: full backend and frontend suites, e2e, CI green, the live smoke again. Update the Traceability Matrix so every report objective shows its final status. Then switch the live app into study mode as docs/study/ describes, and give me the recruitment message and the study link so the study can start.
```

> **Changed by DEC-089:** the last part of step 5 (study mode on the live app, the recruitment message and the study link) waits until the Groq batch has finished.

---

## F7 — User-study analysis

Run this once the study has finished (target: about 64 completers per group).

```
FINISH MODE — Phase F7, user-study analysis. Read CLAUDE.md, progressfile.md (Finish Mode State) and docs/study/ first. Export the study data from the live app (anonymised) into evaluation/study/<date>/raw/, then run study_analysis.ipynb on it: completion counts and dropouts per group, normalised gain per participant, Welch's t-test, Mann–Whitney U, Cohen's d with a 95% CI, and a check of baseline equivalence on the pre-test. Write evaluation/study/<date>/README.md with every number generated from the data. Report the real n even if it's below the target, and say what that does to statistical power. Never impute, simulate or drop participants beyond the pre-registered exclusion rules in docs/study/. If the study could not reach a usable n, document what happened and the real numbers; the project can still be completed with the study reported as a limitation.
```

---

## F8 — Results pack for research paper Part 2

```
FINISH MODE — Phase F8. Read evaluation/reports/LATEST.md, docs/CONTENT_REVIEW.md, the token-optimisation report, the study README (if the study has run) and progressfile.md.

Write docs/research/PART2_RESULTS_PACK.md: one place with everything the Part 2 paper needs, and nothing invented.
- Each finding as one sentence followed by its numbers, CI, test statistic, p-value (Holm-adjusted where relevant) and a link to the raw file it came from.
- The final tables (retrieval-only, with-LLM conditions per provider, ablations, tokens and latency, classifier comparison, injection suite, grading agreement, study results) as Markdown, generated from results.json.
- Figures copied to docs/research/figures/ at 300 dpi.
- Exact model IDs, dates, item counts and failures.
- What changed since the Phase-1 paper (system changes, content review, label adjudication).
- Threats to validity and limitations, exactly as found.
Then list any reading the research still lacks, and why. Update progressfile.md, commit and push.
```

Bring this pack (and the Phase-1 paper) to a writing session to draft Part 2, then run F9.

---

## F9 — Final completion audit and handover

```
FINISH MODE — Phase F9, final audit. Read CLAUDE.md, progressfile.md, docs/FINISH_PLAN.md (the "project is complete when" checklist) and every report under evaluation/ and docs/.

Goal: prove the project is finished, fix whatever isn't, and hand it over.

1. Go through the "project is complete when" checklist and the Finish Mode State. For each item give evidence (file, commit, report, URL or test) or fix it now. Anything that can't be finished gets a written reason in progressfile.md and docs/HANDOVER.md, never a silent tick.
2. Report objectives: every row of the Traceability Matrix shows its final status with evidence. Every LIM-* item is closed or explained as future work. "Human Action Needed" is empty or lists only things outside the project (e.g. renewing free-tier accounts).
3. Code health: full backend and frontend suites, e2e, lint, type checks, build, CI green on main. Search shipped code for TODO, FIXME, placeholder text, mock data and hardcoded model IDs, and fix them. Run a secrets scan over the git history (gitleaks if installed, otherwise a careful grep for known key patterns) and tell me if anything leaked so I can rotate it.
4. Live check: prod_smoke.py against the live URLs, sign-in, a real tutor answer with the trace, a quiz, the dashboard, and the admin provider page (Ollama shown as unavailable in production, with its reason).
5. Research check: every number in docs/research/PART2_RESULTS_PACK.md traces to a raw file and a manifest; no mock-provider result appears in any results table; AI review is never described as human review anywhere in the docs.
6. Write docs/HANDOVER.md: what Cognexa is, live URLs, how to run it locally (with Groq/Gemini or fully offline with Ollama), how to deploy, how to reproduce every evaluation reading, where the results are, accounts and free-tier limits to watch, known limitations and future work.
7. Update CLAUDE.md and README to the final state, mark Finish Mode complete in progressfile.md, commit, push, and print the exact commands for me to tag v1.0 after CI is green.
```

---

## Resume prompt (any phase)

```
FINISH MODE — resume. Read CLAUDE.md, progressfile.md (Finish Mode State, latest Session Log entry) and docs/FINISH_PLAN.md. Run `git status` and `git log --oneline -5`. Tell me in five lines where the current phase stands, then continue from the first unticked checkbox. Same rules as the phase prompt in docs/FINISH_PLAN.md.
```

## Status prompt (any time)

```
FINISH MODE — status only, change nothing. From progressfile.md, git log and evaluation/reports/, list: phases done, current phase and next step, every open Human Action Needed item, and any run that failed or is partial.
```
