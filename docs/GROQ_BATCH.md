# Groq batch: plan and daily-resume procedure

**Status (2026-12-14): stopped after day 1, partial, closed (DEC-100).** What ran: F2 final 30/30, G-2 7/55, G-1 0/55, G-0 3/55; the F2 baseline was not run. The partial runs are in `evaluation/reports/` and appear only in the providers report's Groq column, labelled "partial, not part of any comparison". The plan below is kept as the record. **Original status: plan only. Nothing has been run on Groq under this plan, and nothing will run until the owner says "start Groq".** All token figures are estimates from the partial Groq run `20261211-tp-baseline-groq` (10 items, measured) and the local qwen2.5:3b runs; they are not results and appear in no results table. The real figures will come from the batch's own `raw/calls.jsonl`.

Generator: Groq `openai/gpt-oss-120b`, free tier about **200K tokens/day** (also 8K tokens/minute, 1K requests/day; the tokens-per-day limit is the one that binds). Gemini is used only for embeddings (replay-cached) and, in the judge stage, not at all.

## 1. Token and day estimates

Per-item cost (K tokens, input + output as Groq counts them, including the quick-check second turn of the evaluation learner rule):

| Condition | Per item | Basis |
|---|---|---|
| F2 baseline (all flags off) | 9.7K | measured, partial Groq run (range 9.3K to 12.1K) |
| G-2 / F2 final (shortlist, skip, trim) | about 7K | estimate: classifier input cut about 85% and about 40% of classifier calls skipped (as on qwen2.5:3b), other roles as measured; local checks put it at 6.2K to 7K |
| G-1 plain RAG + LLM | about 4.1K | one answer call, as measured |
| G-0 closed book | about 1.4K | estimate: short prompt, reasoning tokens dominate |

| Option | Runs | Items | Groq tokens | Days at 200K/day | With 10% retries |
|---|---|---|---|---|---|
| (a) F2 confirmation | baseline 30 x 9.7K + final 30 x 7K | 30 | about 501K | **2.5 days** | 2.8 days |
| (b) Matrix on 55 items | G-2 55 x 7K + G-1 55 x 4.1K + G-0 55 x 1.4K | 55 | about 688K | **3.4 days** | 3.8 days |
| (b) with replay of the F2 final | 23 of the 55 items are in the F2 sample; if the F2 final has been run on Groq first, their G-2 calls replay for free (only if every prompt matches) | 55 | about 527K | 2.6 days | 2.9 days |
| (c) Matrix on all 85 items | G-2 85 x 7K + G-1 85 x 4.1K + G-0 85 x 1.4K | 85 | about 1,063K | **5.3 days** | 5.8 days |
| (a) + (b) | both | | about 1,190K | 6.0 days | 6.5 days |

## 2. Recommendation: option (b), 55 items, about 3.4 to 3.8 days

It is the only matrix option that finishes inside the 3 to 4 day target (c needs 5 to 6 days; a alone has no matrix). The F2 confirmation (a) is not dropped: it stays "provisional" (DEC-089) and is run afterwards if the owner wants it, or earlier if the owner prefers it over G-0 (the F2 final run on the 30-item sample also pre-pays 23 items of G-2).

**The 55 items** are the 27 `unnamed_prerequisite` items (the headline set, all of them) plus 28 of the other 58 items, chosen by `evaluation/eval_items.py` with **seed 2026**, before any run:
- Each non-headline category is shuffled with the seed and the categories are interleaved by relative position, so every prefix of the order is close to proportional by category. The first 28 are: direct 11 of 22, multi_concept 7 of 15, misconception 6 of 13, off_topic 4 of 8 (proportional shares are 10.6, 7.2, 6.3 and 3.9).
- The ids are in `evaluation/configs/items/groq55.json` and `item_sets.json`; the set contains the 50-item ablation subset used locally (`ablation50`), so local and Groq results line up on 50 shared items.
- The set was fixed in the commit tagged `eval-freeze` and cannot be changed after seeing a result.

**Why 55 is defensible statistically** (the comparisons are paired by item, Wilcoxon signed-rank with bootstrap CIs and Holm correction, `evaluation/stats.py`):
- The headline claim (GraphRAG vs plain RAG on unnamed prerequisites) uses **all 27** headline items, so it has no sampling error from item selection; only the n = 27 itself limits it.
- For paired tests the smallest standardised paired effect detectable at 80% power, two-sided alpha 0.05, is about 2.8 / sqrt(n): **0.54 for n = 27, 0.38 for n = 55, 0.30 for n = 85**. Going from 55 to 85 items buys only a little more sensitivity for 1.6 more days; going from 27 to 55 buys a lot.
- The other 28 items are a stratified sample of 58 (48% of that population), enough to check that the headline result is not overturned on direct, multi-concept, misconception and off-topic questions. Per-category results on 4 to 11 items are descriptive only and are labelled so.
- Known limits: n = 55 is small, one model, one seed of items; the report says which comparisons are underpowered. Items not in the 55 are "not run on Groq" in the Groq column, never filled in.

## 3. Order and what each run is

`evaluation/configs/groq-g2.yaml`, `groq-g1.yaml`, `groq-g0.yaml` (same flags as the local G-2, G-1, G-0; `replay: all`, throttle 7K tokens/minute and 25 requests/minute). Queue stage 4 runs them in this order: **G-2 first** (largest, and the one the headline needs), then G-1, then G-0. Each config writes `evaluation/reports/20261213-groq-<g2|g1|g0>/` with `raw/items.jsonl`, `raw/calls.jsonl`, `manifest.json`, `summary.json`.

Replay (`replay: all`): every successful Groq call is saved in `evaluation/replay/groq/openai_gpt-oss-120b.jsonl`. If a turn is cut off by the daily limit after its first calls, the next day those calls come back free; an identical call earlier in another run is also reused. Reused calls are listed in the manifest and counted as tokens the configuration uses but not as tokens spent.

## 4. Daily-resume procedure

One command, once a day, in its own PowerShell window (once the free quota has refilled; Groq's limit message says how long to wait, and the run prints it):

```powershell
cd "C:\Users\ASPIRE 7\Desktop\Cognexa"
uv run --project apps/api --group eval python scripts/eval_queue.py --stage 4
```

What happens: finished configs are skipped; a half-finished one continues at its next unfinished item; when Groq answers with its tokens-per-day limit, the run stops cleanly (`status: partial: provider daily limit`), keeps every finished item, and the queue moves on, finds the limit again and ends. Nothing is repeated and nothing is lost if the laptop sleeps or the window closes (every item is saved the moment it finishes; start the same command again).

Check progress at any time (spends no tokens):

```powershell
uv run --project apps/api python scripts/eval_queue.py --stage 4 --status
```

Day-by-day expectation at 200K/day (about 28 G-2 items a day at 7K): day 1 about 28 G-2 items; day 2 G-2 done, G-1 starts; day 3 G-1 done, G-0 starts; day 4 G-0 done (about 3.4 days, 3.8 with retries). If a day yields fewer tokens than 200K, the batch simply takes a day longer.

Rules for every day:
1. Do not use the live app's AI features on the same Groq key during the batch (the live app and the batch share the daily quota); the study launch waits until the batch ends (DEC-089).
2. Do not edit pipeline, prompts or configs after the freeze tag. A bug found is reported, not fixed silently. If a run fails for a reason outside our code (Groq outage), resume the next day.
3. If an item shows `error` in `items.jsonl`, it is retried by the next resume; every attempt stays in the raw files and nothing is selectively re-run (CLAUDE.md §10).
4. If the F2 acceptance rule fails on Groq (final more than 2 points below the baseline), switch off the riskiest flag in a new config (reasoning effort first), re-run only the affected calls (replay), and report every attempt.

After the last day: run Stage 5 with the Groq runs added (`evaluation/matrix_report.py`), fill the "pending" Groq column, refit the Groq token estimator (`scripts/fit_token_estimator.py`), and update this file's status and the Finish Mode State.
