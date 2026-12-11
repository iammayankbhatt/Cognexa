# Aborted run: not a baseline (BUG-069)

This run was stopped by hand after 11 of 30 items and is **not used** in any results table. It is
kept unchanged, as every run is (CLAUDE.md §10).

Why: from item ts-010 on, the classifier call failed on every item and the pipeline answered from
the hybrid fallback instead, so these items measured a degraded system, not the baseline
configuration. The failure was invisible in the run, because the classifier error was swallowed.

Cause (BUG-069, progressfile.md): the classifier's `max_tokens=300` was too small for
`openai/gpt-oss-120b`, which spends 200-330 output tokens on reasoning before the JSON. A
truncated JSON reply is rejected by Groq with HTTP 400 "Failed to validate JSON", a fatal error
that the router does not retry. Re-running the same classifier call by hand gave the same 400 on
3 of the 5 failed items checked (ts-029, ts-031, ts-033); with room to finish, ts-031 and ts-033
needed 381 and 416 output tokens.

Fix: larger caps for the JSON calls (classifier, controller, judge), the classifier error is now
recorded in the trace (`classifier_error`), and `scripts/token_profile.py` counts such an attempt
as failed instead of measuring the fallback. The baseline was run again from scratch as
`20261211-tp-baseline-r2`.

The manifest has no `finished`/`status` because the process was stopped.
