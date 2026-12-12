# F2 token optimisation: provisional results (qwen2.5:3b and offline; Groq confirmation pending)

**Status: provisional (DEC-089).** Every flag below was decided on local `qwen2.5:3b` (Ollama) or offline, without a model. The primary provider, Groq `openai/gpt-oss-120b`, measures the baseline and the final configuration in one batch on the frozen, tagged version after F3, F4 and F6. A flag stays provisional until that batch confirms it; if the Groq final falls more than 2 points below the Groq baseline, the riskiest flag is switched off and only the affected calls re-run (DEC-087, DEC-089).

How the runs were made: `scripts/token_profile.py` on the stratified 30-item sample of the 85-item test set (split in `evaluation/configs/f2_split.json`; the skip thresholds were tuned on the dev split only). Every run uses the evaluation learner rule (DEC-085: a new student who answers a quick check with "I'm not sure."; the continuation's answer is scored and both turns' tokens count) and Gemini `gemini-embedding-001` embeddings (DEC-083). Token counts are the provider-reported counts; replayed calls (DEC-086) are listed in each manifest and excluded from the throttle, not from the per-turn figures. Results from the fake provider appear nowhere here.

Deviations from the F2 prompt: flags are accepted on a local 3B model instead of the primary provider (DEC-087, DEC-089); classifier-side flags were pre-screened with classifier-only runs, which make no controller or answer calls (their token tables show classifier tokens only).

## Runs

- **qwen2.5:3b baseline (flags off)** `20261211-tp-baseline-qwen25`: status complete, 30/30 finished, 0 failed; git 747d9ed; generator ollama:qwen2.5:3b, embeddings gemini:gemini-embedding-001 (dim 768); flags on: none; retrieval only: False; history turns: 0
- **qwen2.5:3b final, attempt 1 (with cache order)** `20261212-tp-final-qwen25`: status complete, 30/30 finished, 0 failed; git 6d386b9; generator ollama:qwen2.5:3b, embeddings gemini:gemini-embedding-001 (dim 768); flags on: opt_catalogue_shortlist, opt_skip_classifier_when_confident, opt_prompt_trim, opt_prompt_cache_order; retrieval only: False; history turns: 0
- **qwen2.5:3b provisional final (shortlist, skip, trim)** `20261212-tp-final2-qwen25`: status complete, 30/30 finished, 0 failed; git 4edb033; generator ollama:qwen2.5:3b, embeddings gemini:gemini-embedding-001 (dim 768); flags on: opt_catalogue_shortlist, opt_skip_classifier_when_confident, opt_prompt_trim; retrieval only: False; history turns: 0
- **pre-screen baseline** `20261211-pre-qwen25-base`: status complete, 30/30 finished, 0 failed; git 747d9ed; generator ollama:qwen2.5:3b, embeddings gemini:gemini-embedding-001 (dim 768); flags on: none; retrieval only: True; history turns: 0
- **pre-screen shortlist** `20261211-pre-qwen25-shortlist`: status complete, 30/30 finished, 0 failed; git 747d9ed; generator ollama:qwen2.5:3b, embeddings gemini:gemini-embedding-001 (dim 768); flags on: opt_catalogue_shortlist; retrieval only: True; history turns: 0
- **pre-screen trim** `20261211-pre-qwen25-trim`: status complete, 30/30 finished, 0 failed; git 747d9ed; generator ollama:qwen2.5:3b, embeddings gemini:gemini-embedding-001 (dim 768); flags on: opt_prompt_trim; retrieval only: True; history turns: 0
- **pre-screen shortlist + cache order** `20261211-pre-qwen25-shortlist-cache`: status complete, 30/30 finished, 0 failed; git 747d9ed; generator ollama:qwen2.5:3b, embeddings gemini:gemini-embedding-001 (dim 768); flags on: opt_catalogue_shortlist, opt_prompt_cache_order; retrieval only: True; history turns: 0
- **pre-screen 4 history turns** `20261211-pre-qwen25-hist4`: status complete, 30/30 finished, 0 failed; git 747d9ed; generator ollama:qwen2.5:3b, embeddings gemini:gemini-embedding-001 (dim 768); flags on: none; retrieval only: True; history turns: 4
- **pre-screen 4 history turns + compaction** `20261211-pre-qwen25-hist4-compact`: status complete, 30/30 finished, 0 failed; git 747d9ed; generator ollama:qwen2.5:3b, embeddings gemini:gemini-embedding-001 (dim 768); flags on: opt_history_compact; retrieval only: True; history turns: 4
- **Groq baseline, partial (stopped, DEC-089)** `20261211-tp-baseline-groq`: status stopped before the end (no status in the manifest), 10/? finished, 4 failed; git 747d9ed; generator groq:openai/gpt-oss-120b, embeddings gemini:gemini-embedding-001 (dim 768); flags on: none; retrieval only: False; history turns: 0

## Acceptance (accuracy@1 and prerequisite hit rate within 2.0 pp of the compared run, on the items both finished)

| Optimisation | Compared with | Items | Δ acc@1 (pp) | Δ PHR (pp) | Δ classifier in | Δ controller in | Δ answer in | Δ input / turn | Decision |
|---|---|---|---|---|---|---|---|---|---|
| Provisional final: shortlist, skip, trim (qwen2.5:3b provisional final (shortlist, skip, trim)) | qwen2.5:3b baseline (flags off) | 30 | +25.9 | +0.0 | -84.6% | -12.7% | +0.6% | -50.3% | **accepted** |
| Attempt 1: shortlist, skip, trim, cache order (qwen2.5:3b final, attempt 1 (with cache order)) | qwen2.5:3b baseline (flags off) | 30 | +22.2 | +22.2 | -84.4% | -11.3% | +2.8% | -49.4% | **accepted** |
| OPT_CATALOGUE_SHORTLIST (pre-screen shortlist) | pre-screen baseline | 30 | +14.8 | +22.2 | -73.4% | n/a | n/a | -73.4% | **accepted** |
| OPT_PROMPT_TRIM (pre-screen trim) | pre-screen baseline | 30 | +7.4 | +0.0 | -2.3% | n/a | n/a | -2.3% | **accepted** |
| OPT_PROMPT_CACHE_ORDER, its own effect (on top of the shortlist) (pre-screen shortlist + cache order) | pre-screen shortlist | 30 | -11.1 | +11.1 | +0.9% | n/a | n/a | +0.9% | rejected |
| OPT_PROMPT_CACHE_ORDER with the shortlist, against no flags (pre-screen shortlist + cache order) | pre-screen baseline | 30 | +3.7 | +33.3 | -73.2% | n/a | n/a | -73.2% | **accepted** |
| OPT_HISTORY_COMPACT (pre-screen 4 history turns + compaction) | pre-screen 4 history turns | 30 | -7.4 | -22.2 | -1.6% | n/a | n/a | -1.6% | rejected |

## Offline decisions (no LLM calls; classifications held fixed from the source run)

| Optimisation | Items | Concept acc@1 (baseline → flag) | PHR (baseline → flag) | Estimated prompt tokens / turn (baseline → flag) | Classifier skipped | Shortlist recall | Decision | Raw files |
|---|---|---|---|---|---|---|---|---|
| OPT_SKIP_CLASSIFIER_WHEN_CONFIDENT (0.71 / 0.02, gemini-embedding-001) | 30 | 59.3% → 74.1% | 55.6% → 66.7% | 8,171 → 6,360 | 11 | n/a | **accepted** | [items](../20261212-off-qwen25-skip/raw/items.jsonl) · [summary](../20261212-off-qwen25-skip/summary.json) · [manifest](../20261212-off-qwen25-skip/manifest.json) |
| OPT_INTENT_BUDGET | 30 | 59.3% → 59.3% | 55.6% → 33.3% | 8,171 → 7,576 | 0 | n/a | rejected | [items](../20261212-off-qwen25-budget/raw/items.jsonl) · [summary](../20261212-off-qwen25-budget/summary.json) · [manifest](../20261212-off-qwen25-budget/manifest.json) |
| OPT_PROMPT_TRIM (prompt size only) | 30 | 59.3% → 59.3% | 55.6% → 55.6% | 8,171 → 7,908 | 0 | n/a | not decided offline (classifier prompt changes) | [items](../20261212-off-qwen25-trim/raw/items.jsonl) · [summary](../20261212-off-qwen25-trim/summary.json) · [manifest](../20261212-off-qwen25-trim/manifest.json) |
| OPT_PROMPT_CACHE_ORDER (prompt size only) | 30 | 59.3% → 59.3% | 55.6% → 55.6% | 8,171 → 8,171 | 0 | n/a | not decided offline (classifier prompt changes) | [items](../20261212-off-qwen25-cache/raw/items.jsonl) · [summary](../20261212-off-qwen25-cache/summary.json) · [manifest](../20261212-off-qwen25-cache/manifest.json) |
| OPT_CATALOGUE_SHORTLIST (prompt size, shortlist recall) | 30 | 59.3% → 59.3% | 55.6% → 55.6% | 8,171 → 4,467 | 0 | 100.0% | not decided offline (classifier prompt changes) | [items](../20261212-off-qwen25-shortlist/raw/items.jsonl) · [summary](../20261212-off-qwen25-shortlist/summary.json) · [manifest](../20261212-off-qwen25-shortlist/manifest.json) |
| Shortlist + skip + trim + cache order together (prompt size) | 30 | 59.3% → 74.1% | 55.6% → 66.7% | 8,171 → 3,799 | 11 | 100.0% | not decided offline (classifier prompt changes) | [items](../20261212-off-qwen25-combined/raw/items.jsonl) · [summary](../20261212-off-qwen25-combined/summary.json) · [manifest](../20261212-off-qwen25-combined/manifest.json) |

## Tokens per turn: full turns, qwen2.5:3b

| Configuration | Items | Input tokens / turn (mean / median / p95) | Output tokens / turn (mean / median / p95) | Cached input (mean) | Latency ms (mean / median / p95) | Raw files |
|---|---|---|---|---|---|---|
| qwen2.5:3b baseline (flags off) | 30 | 8,314 / 8,714 / 9,265 | 390 / 424 / 607 | 0 | 16,540 / 21,461 / 34,500 | [items](../20261211-tp-baseline-qwen25/raw/items.jsonl) · [calls](../20261211-tp-baseline-qwen25/raw/calls.jsonl) · [manifest](../20261211-tp-baseline-qwen25/manifest.json) |
| qwen2.5:3b final, attempt 1 (with cache order) | 30 | 4,209 / 4,694 / 5,413 | 400 / 368 / 831 | 0 | 27,762 / 31,304 / 46,468 | [items](../20261212-tp-final-qwen25/raw/items.jsonl) · [calls](../20261212-tp-final-qwen25/raw/calls.jsonl) · [manifest](../20261212-tp-final-qwen25/manifest.json) |
| qwen2.5:3b provisional final (shortlist, skip, trim) | 30 | 4,129 / 4,708 / 5,398 | 382 / 382 / 671 | 0 | 26,531 / 28,796 / 41,671 | [items](../20261212-tp-final2-qwen25/raw/items.jsonl) · [calls](../20261212-tp-final2-qwen25/raw/calls.jsonl) · [manifest](../20261212-tp-final2-qwen25/manifest.json) |

### Input tokens by call role: full turns, qwen2.5:3b

| Configuration | Classifier in | Controller in | Answer in | Answer out (incl. reasoning) |
|---|---|---|---|---|
| qwen2.5:3b baseline (flags off) | 4,877 / 4,876 / 4,885 | 602 / 650 / 781 | 2,836 / 3,180 / 3,649 | 227 / 198 / 500 |
| qwen2.5:3b final, attempt 1 (with cache order) | 759 / 1,176 / 1,245 | 534 / 538 / 694 | 2,916 / 3,172 / 3,538 | 275 / 214 / 637 |
| qwen2.5:3b provisional final (shortlist, skip, trim) | 751 / 1,164 / 1,233 | 525 / 562 / 696 | 2,852 / 3,321 / 3,538 | 260 / 204 / 613 |

### Quality: full turns, qwen2.5:3b

| Configuration | Items | Concept acc@1 | acc@3 | Prerequisite hit rate | Off-topic declined | Off-topic override (all / on off-topic items) | Shortlist recall | Classifier skipped |
|---|---|---|---|---|---|---|---|---|
| qwen2.5:3b baseline (flags off) | 27 | 59.3% | 63.0% | 55.6% | 100.0% (n=3) | 0 / 0 | n/a | 0 |
| qwen2.5:3b final, attempt 1 (with cache order) | 27 | 81.5% | 96.3% | 77.8% | 66.7% (n=3) | 1 / 1 | 100.0% | 11 |
| qwen2.5:3b provisional final (shortlist, skip, trim) | 27 | 85.2% | 96.3% | 55.6% | 100.0% (n=3) | 0 / 0 | 100.0% | 11 |

## Tokens per turn: classifier-only pre-screens, qwen2.5:3b

| Configuration | Items | Input tokens / turn (mean / median / p95) | Output tokens / turn (mean / median / p95) | Cached input (mean) | Latency ms (mean / median / p95) | Raw files |
|---|---|---|---|---|---|---|
| pre-screen baseline | 30 | 4,877 / 4,876 / 4,885 | 111 / 129 / 157 | 0 | 1,776 / 2,156 / 3,375 | [items](../20261211-pre-qwen25-base/raw/items.jsonl) · [calls](../20261211-pre-qwen25-base/raw/calls.jsonl) · [manifest](../20261211-pre-qwen25-base/manifest.json) |
| pre-screen shortlist | 30 | 1,296 / 1,294 / 1,344 | 90 / 80 / 157 | 0 | 8,061 / 8,187 / 10,390 | [items](../20261211-pre-qwen25-shortlist/raw/items.jsonl) · [calls](../20261211-pre-qwen25-shortlist/raw/calls.jsonl) · [manifest](../20261211-pre-qwen25-shortlist/manifest.json) |
| pre-screen trim | 30 | 4,766 / 4,764 / 4,774 | 113 / 121 / 183 | 0 | 3,624 / 2,883 / 4,375 | [items](../20261211-pre-qwen25-trim/raw/items.jsonl) · [calls](../20261211-pre-qwen25-trim/raw/calls.jsonl) · [manifest](../20261211-pre-qwen25-trim/manifest.json) |
| pre-screen shortlist + cache order | 30 | 1,308 / 1,306 / 1,356 | 104 / 83 / 188 | 0 | 6,154 / 5,812 / 8,375 | [items](../20261211-pre-qwen25-shortlist-cache/raw/items.jsonl) · [calls](../20261211-pre-qwen25-shortlist-cache/raw/calls.jsonl) · [manifest](../20261211-pre-qwen25-shortlist-cache/manifest.json) |
| pre-screen 4 history turns | 30 | 5,205 / 5,216 / 5,263 | 110 / 105 / 179 | 0 | 5,890 / 5,773 / 10,844 | [items](../20261211-pre-qwen25-hist4/raw/items.jsonl) · [calls](../20261211-pre-qwen25-hist4/raw/calls.jsonl) · [manifest](../20261211-pre-qwen25-hist4/manifest.json) |
| pre-screen 4 history turns + compaction | 30 | 5,121 / 5,128 / 5,161 | 100 / 100 / 203 | 0 | 4,969 / 4,984 / 8,250 | [items](../20261211-pre-qwen25-hist4-compact/raw/items.jsonl) · [calls](../20261211-pre-qwen25-hist4-compact/raw/calls.jsonl) · [manifest](../20261211-pre-qwen25-hist4-compact/manifest.json) |

### Input tokens by call role: classifier-only pre-screens, qwen2.5:3b

| Configuration | Classifier in | Controller in | Answer in | Answer out (incl. reasoning) |
|---|---|---|---|---|
| pre-screen baseline | 4,877 / 4,876 / 4,885 | n/a | n/a | n/a |
| pre-screen shortlist | 1,296 / 1,294 / 1,344 | n/a | n/a | n/a |
| pre-screen trim | 4,766 / 4,764 / 4,774 | n/a | n/a | n/a |
| pre-screen shortlist + cache order | 1,308 / 1,306 / 1,356 | n/a | n/a | n/a |
| pre-screen 4 history turns | 5,205 / 5,216 / 5,263 | n/a | n/a | n/a |
| pre-screen 4 history turns + compaction | 5,121 / 5,128 / 5,161 | n/a | n/a | n/a |

### Quality: classifier-only pre-screens, qwen2.5:3b

| Configuration | Items | Concept acc@1 | acc@3 | Prerequisite hit rate | Off-topic declined | Off-topic override (all / on off-topic items) | Shortlist recall | Classifier skipped |
|---|---|---|---|---|---|---|---|---|
| pre-screen baseline | 27 | 59.3% | 63.0% | 55.6% | 100.0% (n=3) | 0 / 0 | n/a | 0 |
| pre-screen shortlist | 27 | 74.1% | 81.5% | 77.8% | 100.0% (n=3) | 0 / 0 | 100.0% | 0 |
| pre-screen trim | 27 | 66.7% | 66.7% | 55.6% | 33.3% (n=3) | 2 / 2 | n/a | 0 |
| pre-screen shortlist + cache order | 27 | 63.0% | 74.1% | 88.9% | 33.3% (n=3) | 5 / 2 | 100.0% | 0 |
| pre-screen 4 history turns | 27 | 59.3% | 63.0% | 55.6% | 33.3% (n=3) | 2 / 2 | n/a | 0 |
| pre-screen 4 history turns + compaction | 27 | 51.9% | 70.4% | 33.3% | 66.7% (n=3) | 1 / 1 | n/a | 0 |

## Tokens per turn: Groq gpt-oss-120b, partial evidence only

| Configuration | Items | Input tokens / turn (mean / median / p95) | Output tokens / turn (mean / median / p95) | Cached input (mean) | Latency ms (mean / median / p95) | Raw files |
|---|---|---|---|---|---|---|
| Groq baseline, partial (stopped, DEC-089) | 10 | 9,039 / 9,180 / 9,694 | 1,359 / 1,354 / 1,679 | 973 | 15,416 / 16,374 / 25,858 | [items](../20261211-tp-baseline-groq/raw/items.jsonl) · [calls](../20261211-tp-baseline-groq/raw/calls.jsonl) · [manifest](../20261211-tp-baseline-groq/manifest.json) |

### Input tokens by call role: Groq gpt-oss-120b, partial evidence only

| Configuration | Classifier in | Controller in | Answer in | Answer out (incl. reasoning) |
|---|---|---|---|---|
| Groq baseline, partial (stopped, DEC-089) | 4,999 / 4,996 / 5,019 | 771 / 734 / 883 | 3,269 / 3,404 / 3,866 | 811 / 845 / 900 |

### Quality: Groq gpt-oss-120b, partial evidence only

| Configuration | Items | Concept acc@1 | acc@3 | Prerequisite hit rate | Off-topic declined | Off-topic override (all / on off-topic items) | Shortlist recall | Classifier skipped |
|---|---|---|---|---|---|---|---|---|
| Groq baseline, partial (stopped, DEC-089) | 10 | 80.0% | 90.0% | 100.0% | n/a (n=0) | 0 / 0 | n/a | 0 |

## Provisional decisions

- **Provisionally accepted, on by default in the frozen version:** `OPT_CATALOGUE_SHORTLIST` (K = 12), `OPT_SKIP_CLASSIFIER_WHEN_CONFIDENT` (thresholds 0.71 / 0.02 for `gemini:gemini-embedding-001`, tuned on the dev split) and `OPT_PROMPT_TRIM`. Each passed its own check above, and the three passed together in the full-turn provisional final.
- **Rejected:** `OPT_PROMPT_CACHE_ORDER` fails its own check: against the shortlist alone (the comparison that isolates it) accuracy@1 falls by more than the tolerance; it passes only against the flags-off baseline, where the shortlist's gain hides it, and it saves nothing on Ollama. `OPT_INTENT_BUDGET` lowers the prerequisite hit rate in the offline evaluation (smaller budgets cut the prerequisite chunks first). `OPT_HISTORY_COMPACT` lowers both metrics in the 4-history-turn pre-screen. All three stay in the code, off, so F5 can still measure them.
- **Final configuration, two attempts (both reported):** attempt 1 included `OPT_PROMPT_CACHE_ORDER` before its isolating comparison was read; it is kept as run `20261212-tp-final-qwen25`. Its latency is not comparable: the backend test suite ran on the same laptop during the run. The provisional final is attempt 2, without cache order, run with nothing else running.
- **What else differs between the baseline and attempt 2:** attempt 2 ran after the F3 content review, so 13 concepts' notes (and hence some retrieved chunks in answer prompts) changed slightly; the classifier catalogue (`concepts.yaml`) did not change. To keep the questions and gold labels identical, attempt 2 used `testset.v1.jsonl`, the version the baseline ran on (the F3 adjudication changed ts-043's wording and ts-075's labels, both in the sample); the file and its hash are in the manifest. Two code fixes landed in between and only matter when something fails: BUG-071 (batched cache I/O) and BUG-074 (no shortlist when the embedding search fails). Controller calls whose prompt was identical to attempt 1 were replayed from it (DEC-086, listed in the manifest's `replay.reuses`), so the latency figures for attempt 2 include replayed calls and are not a clean latency measurement.
- **Not decided before the Groq batch:** `OPT_REASONING_EFFORT=low`. It cannot be pre-screened locally (qwen2.5:3b takes no reasoning effort), so it stays off (the provider default) and is tested in the Groq batch as part of the final configuration; it is the first flag to drop if the final misses the tolerance.
- The skip flag raises accuracy on qwen2.5:3b because the hybrid ranking is more accurate than this small model's classifier on decisive items. On a stronger classifier the same skip can lower accuracy; the Groq batch decides.

## Provider prompt caching

Groq's documentation (checked 2026-12-11) says prompt caching is automatic for `openai/gpt-oss-120b`, on exact prefix matches, and reports hits in `usage.prompt_tokens_details.cached_tokens`. The partial Groq run's cached-input column above is the only evidence so far. No token saving from caching is claimed until the Groq batch shows it; `OPT_PROMPT_CACHE_ORDER` is accepted provisionally on quality only, and Ollama has no such cache.

## Reasoning effort reported by Groq

The partial Groq run sent no `reasoning_effort` (provider default, DEC-088). The responses carry no field that names the effort used (`provider_meta` in `raw/calls.jsonl` lists the fields returned); the default is visible only through the reasoning-token counts in those files.

## Calibrated token estimator

Fitted by `scripts/fit_token_estimator.py` on the provider-reported prompt tokens of every real call in the qwen2.5:3b baseline and the two Groq baseline attempts: reported tokens ≈ chars / chars_per_token + tokens_per_message × messages, least squares per provider and model. The fit, its sample size and its error beside the 4-characters rule are stored in `apps/api/app/llm/token_calibration.json`; the method is documented in `apps/api/app/llm/tokens.py`. `TOKEN_ESTIMATOR` stays `chars4` by default: the calibrated estimate changes how much context fits the budget, which was not measured. The Groq fit is refitted on the Groq batch.

## Off-topic questions and the BUG-066 override

The quality tables report off-topic declines and the BUG-066 override counts. The override accepts a question that the classifier calls off-topic when retrieval finds a strong on-topic match, so a truly off-topic question can be answered. F5 reports off-topic refusal accuracy with these counts for every run.
In attempt 1, item ts-079 ("What is the capital of Australia?") went through this way: qwen2.5:3b marked it off-topic but also picked `complexity_classes` with high confidence (its stated reason was that the question is about geography), so the override accepted it; the answer step then declined in its text. The quality tables count such an item as not declined.

---
Generated by `scripts/token_report.py` from the spec `evaluation/configs/f2_report.json`. Every number above is computed from the linked raw files.
