# Stage 2 notes, 2026-12-13 (local qwen2.5:3b)

Written after the first part of the run. Raw records are unchanged; this file and the `post_hoc_notes` field in three manifests are the only additions.

## Stalls (what happened, with evidence)
| Run | Item | Call | Wall clock | Evidence |
|---|---|---|---|---|
| g2-r1 | ts-005 | controller (call 0) | 4988 s (item 5014 s) | Windows Kernel-Power: 14:15:15 "entering sleep, reason Battery" (critical-battery trigger), resumed 14:15:22, power-source change 15:38:20; Ollama `POST /api/chat 200 1h23m0s` logged at 15:38:22 |
| g0-r1 | ts-040 | answer (call 0) | 15568 s | 16:44:32 "entering sleep, reason Battery", resumed 16:44:41, power-source change 21:03:50; Ollama `POST /api/chat 200 4h19m20s` logged at 21:03:56 |

* Not an Ollama hang, a looping answer, a timeout or a lost connection: both calls ended with `200`, and the output token counts are normal (77 and 146 for ts-005, 375 for ts-040). The answers are complete generations, so they stay in every accuracy and quality metric.
* Each stalled call ran once (`attempts` = 1) and no restart was involved; the driver was not restarted for these two items.
* The httpx read timeout (600 s) did not fire because the laptop's suspended time is not counted by the monotonic clock the timeout uses.
* Latency statistics exclude items over 300 s; the report lists them as outliers.

## Other events in the same period
* g1-r1 ts-036: attempt 1 failed with "token repeat limit reached" (22 s), attempt 2 succeeded. Both records kept.
* 16:20 IST: Ollama logged a CUDA out-of-memory on one chat request (HTTP 500 after 37.9 s) and restarted its runner. The only call in these runs with two provider attempts is g1-r1 ts-019 (answer, 28 s); I did not verify that it is the same event, so no link is claimed. No item has an unexplained error.
* Earlier and unrelated (dry runs, 13:03 and 13:11): two `/api/chat` calls of 1 m 0 s and one `/api/embed` 400 after 8 m 30 s during the judge dry run.

## Budget change (not a pipeline change)
* Stage 2 was declared as 5 h wall clock (deadline 19:12 IST). The two stalls used 5.7 h of that wall clock; real compute for the three finished runs was about 68 min (G-2 39, G-1 23, G-0 first 40 items 7).
* The driver subtracts earlier sessions' wall-clock time, so a plain restart stopped at once ("not run, time budget" for the remaining configs). Decision DEC-099: resume with `--budget-hours 11` (about 7 h already counted plus about 4 h for the remaining queue, estimated at 3 h of compute), declared in the scope file.
* `scripts/eval_supervise.py` restarts the driver when no raw file changes for 15 minutes.

## Harness change after the stalls (not pipeline, prompts or flags)
`evaluation/call_guard.py` wraps the LLM router in `scripts/eval_run.py`: a 300 s wall-clock timeout per model call, one retry, then the call raises, so the item is recorded as failed and retried by the item loop, never skipped. Timeouts are written to `raw/stalls.jsonl`. Runs started after this change (configs after g0-r1 in the queue) use it; g2-r1, g1-r1 and g0-r1 ran without it.
