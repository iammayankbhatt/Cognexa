# Dry run, default thinking: excluded from every result

3 items (ts-023, ts-024, ts-025) of G-2 on gemini-3.6-flash with the model's default thinking, run
2026-12-14 to check output limits before the full batch. Every answer call stopped at the frozen
900-token limit with 850 to 861 thinking tokens and only 35 to 46 visible tokens (answers of about
170 characters, cut off). Decision: set the Gemini thinking level to `minimal` for the batch (plan
file `20261214-gemini-plan.json`, decision_1). Because the settings changed, these items are a dry
run, never a result. Their cost (about Rs 2.7) still counts toward the Rs 250 cap, as every real
call does. The matching replay entries are kept in
`evaluation/replay/gemini/gemini-3.6-flash.dry-default-thinking.jsonl` and are not used.
