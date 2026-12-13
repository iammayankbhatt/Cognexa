# Latest evaluation results

**Local results (qwen2.5:3b), run 2026-12-13:** [20261213-final/README.md](20261213-final/README.md). Every number there is produced by `evaluation/matrix_report.py` from the raw files listed in each run's `manifest.json`. The Groq column reads "pending": nothing has run on Groq yet (plan: [docs/GROQ_BATCH.md](../../docs/GROQ_BATCH.md)).

* Scope of the first local session: [20261213-stage1-scope.json](20261213-stage1-scope.json), [20261213-stage2-scope.json](20261213-stage2-scope.json), [20261213-stage3-scope.json](20261213-stage3-scope.json).
* Stalls, budget change and harness guard: [20261213-stage2-notes.md](20261213-stage2-notes.md).
* Frozen code: git tag `eval-freeze` (`c452037`). Later commits touch the harness only (timeout guard, supervisor, report); the pipeline, prompts, flags and configs are unchanged.
* Runs started before the timeout guard (G-0, G-1, G-2 first run) are marked in their manifests; the guard changes nothing about what is measured.
