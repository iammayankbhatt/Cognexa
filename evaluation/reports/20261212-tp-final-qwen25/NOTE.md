# Final configuration, attempt 1 (kept; superseded by attempt 2)

This run used shortlist, skip, trim and cache order. It is kept and reported as attempt 1 of the
provisional final (CLAUDE.md §10: every run is kept and reported).

- Cache order was included before its isolating comparison (shortlist + cache order against the
  shortlist alone) had been read. That comparison fails the 2-point tolerance on accuracy@1, so
  the flag is rejected and attempt 2 (`20261212-tp-final2-qwen25`) runs without it.
- Latency in this run is not comparable with the baseline: the backend test suite ran on the
  same laptop at the same time. Token counts and quality are unaffected.
