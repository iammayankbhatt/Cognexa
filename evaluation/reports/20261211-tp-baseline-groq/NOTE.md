# Partial run: stopped by decision (DEC-089), not a complete baseline

This Groq `openai/gpt-oss-120b` baseline (30-item sample, all F2 flags off, reasoning effort at
the provider default) was stopped by hand on 2026-12-12 at git SHA `332a4e4`. It is kept
unchanged, as every run is (CLAUDE.md §10), and is reported as **partial**.

State when stopped (from `raw/items.jsonl` and `raw/calls.jsonl`):

- 10 of 30 items finished: ts-001, ts-002, ts-003, ts-007, ts-009, ts-010, ts-015, ts-021,
  ts-029, ts-031.
- 4 failed attempts, all on Groq's daily token limit (TPD 200,000): ts-002 three times (it then
  finished on the fourth attempt), ts-033 once (not finished).
- 20 items not started.
- 1 of the 10 finished items got a quick check (ts-031), so the turn count was 2.

Why it was stopped: the plan changed (DEC-089). F3 content review will change the notes, the
questions and possibly the gold labels, so a baseline measured now would not describe the
system that is finally evaluated. All Groq measurements (the F2 baseline and final
configuration, and the F5 Groq runs of G-0, G-1 and G-2) now run in one batch on the frozen,
tagged version after F3, F4 and F6.

These 10 items are used only as **provisional evidence**: the Groq token figures per call role
for the token estimate, the calibrated estimator's Groq fit, and the first evidence of Groq
prompt caching (`cached_tokens`). They are not the F2 baseline, and the post-freeze baseline
does not reuse them unless every prompt matches exactly (replay cache, DEC-086).

The manifest has no `finished`/`status` because the process was stopped.
