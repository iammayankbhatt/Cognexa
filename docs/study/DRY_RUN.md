# Dry run of the study flow

**Purpose:** prove the whole flow works end to end before real participants arrive: consent, pre-test, group assignment, learning, post-test, export, analysis script. **Test accounts are fake and are never part of any analysis.**

## Rules that keep test data out of the results
1. Run it on the **local stack** (local Supabase + local Postgres), never on the live site or the production database. Local data cannot reach the live export.
2. Fake accounts use e-mails like `dryrun-01@cognexa-test.invalid` and display names starting `TEST-DATA`. The participant codes in a local export are salted differently; they are never copied into `evaluation/study/`.
3. If anyone ever signs up a test account on the live site, withdraw it on its Study page before the real export. The analysis script refuses ids starting `synthetic`, `test-` or `dryrun`.
4. The output of a dry run is only used to confirm the flow and the CSV columns. No number from it is reported. The CSV for testing the analysis code is the synthetic fixture `apps/api/tests/fixtures/study_export_SYNTHETIC.csv`.

## Procedure
```bash
docker compose up -d && npx supabase start -x realtime,storage-api,imgproxy,studio,edge-runtime,logflare,vector,supavisor,postgres-meta
cd apps/api && STUDY_MODE=true uv run uvicorn app.main:app --port 8000   # and: cd apps/web && npm run dev
```
1. Admin → User study: assignment `random`, post-test unlock "0 days" for the rehearsal, switch on.
2. Create four test accounts (sign up, read the code from the local mail UI http://127.0.0.1:54324).
3. For each: consent → pre-test (answer a few, submit) → check a group was assigned and the groups stay balanced (2 + 2) → use the tutor/quiz once → post-test → submit.
4. One of the four withdraws; check it vanishes from the export.
5. Export the CSV; check the columns, that there is no e-mail or name, and that the withdrawn person is absent.
6. Run `evaluation/study_stats.py` on the export with `--allow-synthetic` removed: it refuses (participant codes are hashes, so for the rehearsal copy the CSV and rename codes `dryrun-01..`, then use `--allow-synthetic`). Expect a "pilot / underpowered" or "no tests" result. This only checks that the script runs.
7. Delete the test accounts (Admin → Users) and stop the stack.

## Record
Record the date, who ran it and what was found in progressfile.md. The automated equivalent (consent, pre-test, assignment, gating, post-test, withdraw, export) is `apps/api/tests/test_study_api.py`.
