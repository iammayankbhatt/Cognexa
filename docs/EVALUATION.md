# Evaluation: how every reading is produced and reproduced

Rules (CLAUDE.md §10): every number in a report, paper or slide comes from a script in this repository, run on real providers, with its raw per-item output under `evaluation/reports/<run-id>/raw/` and a `manifest.json` (git SHA, date, provider and exact model id for every role, temperature, seed, max tokens, retrieval mode, every flag, item count, failures). Results from the fake provider are pipeline checks and never go into a results table. Anything dropped for time is listed as "not run" and never silently omitted.

**Where the results are:** `evaluation/reports/LATEST.md` points to the real reports: the local report (`evaluation/matrix_report.py`) and the providers report (`evaluation/provider_report.py`: local qwen2.5:3b vs Gemini 3.6 flash on all 85 items, judged metrics, ablations, spend). The Groq batch stopped after day 1 and stays partial (owner decision, DEC-100); its column takes part in no comparison. The results pack for the paper, with figures and the readings we do not have, is `docs/research/PART2_RESULTS_PACK.md`. **No user study was run** (future work).

## The experiment matrix

| Id | What it is | Needs a model? |
|---|---|---|
| RO-1 | Plain RAG retrieval (vector top-k over the same chunks) | no (query embedding only) |
| RO-2 | GraphRAG retrieval: hybrid non-LLM classifier (full-text + embeddings, rank fusion) and graph traversal | no |
| RO-3 | RO-2 without traversal (matched concepts only): what traversal adds | no |
| G-0 | Closed book: the question alone, no retrieval | generator |
| G-1 | Plain RAG + LLM answer | generator |
| G-2 | The full system: LLM classifier, traversal, agentic step, the F2 provisional flags | generator |
| G-3 | G-2 with the hybrid classifier instead of the LLM classifier | generator |
| G-4 | G-2 without the agentic step | generator |
| G-5 | G-2 with every F2 flag off | generator |

Also: three repeats of G-1 and G-2 (headline set), the 15-attack injection suite, short-answer grader agreement with the answer key, a history check (4 earlier turns, with and without history compaction), the diagnostic rate (share of on-topic turns where the tutor asked a quick check; DEC-085) and off-topic refusal accuracy with the BUG-066 override counts. Judged metrics (RAGAs faithfulness, answer relevancy, answer correctness) use a different, weaker local judge model and are secondary.

Item sets (`evaluation/eval_items.py`, seed 2026, fixed before any run): `headline27` (the 27 unnamed-prerequisite items), `ablation50` (headline + 23 seeded, category-stratified), `groq55` (headline + 28), and `judge_order` (headline first, then the seeded stratified order). Metrics: concept accuracy@1 and @3, prerequisite hit rate (PHR: the retrieved context holds a chunk from every gold prerequisite), off-topic decline, tokens by role, latency, failures.

## Where the results are

[evaluation/reports/LATEST.md](../evaluation/reports/LATEST.md) points to the latest report. No number is copied into this file by hand.

## Reproducing a run

Everything that defines a run is a config in `evaluation/configs/*.yaml` (made by `evaluation/make_configs.py`, committed before the run, copied with its SHA-256 into the manifest). Needs the local stack (`docker compose up -d`, Neo4j seeded and the content seeded with `scripts/seed_*.py`), Ollama with `qwen2.5:3b`, `llama3.2:3b` and `nomic-embed-text`, and a `GEMINI_API_KEY` for embeddings (replay-cached in `evaluation/replay/gemini/`).

```powershell
cd "C:\Users\ASPIRE 7\Desktop\Cognexa"
uv run --project apps/api --group eval python scripts/eval_queue.py --stage 1      # retrieval only (RO-1, RO-2, RO-3)
uv run --project apps/api --group eval python scripts/eval_queue.py --stage 2      # generation, 5 h budget
uv run --project apps/api --group eval python scripts/eval_queue.py --stage 3      # judging, 3 h budget
uv run --project apps/api --group eval python scripts/eval_queue.py --stage 2 --status   # progress, no cost
uv run --project apps/api --group eval python evaluation/matrix_report.py --out evaluation/reports/20261213-local
```

A single config: `uv run --project apps/api python scripts/eval_run.py --config evaluation/configs/g2-r1.yaml [--resume] [--limit 3 --dry-run]`. Every item is saved the moment it finishes; starting the same command again resumes and repeats nothing. `--dry-run` writes to `<run-id>-dry/` (git-ignored) and is never reported.

## Statistics

`evaluation/stats.py`: paired Wilcoxon signed-rank (normal approximation, zero differences dropped) with the matched-pairs rank-biserial effect size, percentile bootstrap 95% CI of the mean paired difference (seeded), and Holm correction within each stated family of comparisons. Reported per overall set, for the 27 headline items, and per category (descriptive only; cells are small).

## Offline retrieval-only run, no keys (pipeline check)

`evaluation/ragas_eval.py --offline` with fake models checks the pipeline only. Its output (`evaluation/reports/fake-offline-full/`) is labelled a pipeline check and is not a result.

## Other documents

- Content review and gold labels: docs/CONTENT_REVIEW.md. Token optimisation: `evaluation/reports/20261212-token-optimisation/summary.md`.
- Groq plan and daily resume (batch stopped after day 1, partial): docs/GROQ_BATCH.md. Gemini plans: `evaluation/reports/20261214-gemini-plan.json`, `evaluation/reports/20261214-gemini-extra-plan.json`.
- Results pack and figures: `uv run --project apps/api --group eval python evaluation/provider_report.py` (writes the providers report, the pack and `docs/research/figures/`).
- User study plan (prepared, not executed; no study was run): docs/study/ANALYSIS_PLAN.md.

## Stalls and latency

A laptop that sleeps in the middle of a model call can leave one call hanging for hours. In the first local run two calls stalled this way (ts-005 in G-2: 83 min; ts-040 in G-0: 4 h 19 min) because the laptop slept on a critical-battery trigger; the output was complete and normal. The causes and evidence are in `evaluation/reports/20261213-stage2-notes.md`. The report excludes any item slower than 5 minutes from every latency statistic and lists it as an outlier; accuracy and quality metrics keep it unless the answer itself is invalid. From then on `evaluation/call_guard.py` applies a 5-minute wall-clock timeout per call with one retry, then records the item as failed (`raw/stalls.jsonl`); `scripts/eval_supervise.py` restarts a driver that makes no progress for 15 minutes.
