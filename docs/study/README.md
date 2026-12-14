# Cognexa user study kit

Study question: do **adaptive next-step recommendations** (the graph-based recommender) lead to a larger **normalised learning gain** than **non-adaptive recommendations** (the baseline) when students learn Data Structures & Algorithms with Cognexa?

**Status: prepared, not executed.** The kit was written 2026-12-13. On 2026-12-14 the owner decided that no user study will be run in this project (DEC-100): no participant was recruited, no study data exists, n = 0, and the ethics request and recruitment were dropped. The kit, the pre-registered analysis plan and the tested analysis code stay here as future work.

| Document | What it is |
|---|---|
| [ANALYSIS_PLAN.md](ANALYSIS_PLAN.md) | The fixed analysis plan: outcome, tests, effect size, sample size, exclusions, pilot option. Committed before any data. |
| [PARTICIPANT_INFORMATION_SHEET.md](PARTICIPANT_INFORMATION_SHEET.md) | What a student reads before agreeing. |
| [CONSENT_FORM.md](CONSENT_FORM.md) | The consent wording (the app's consent step carries the same points). |
| [RECRUITMENT_MESSAGE.md](RECRUITMENT_MESSAGE.md) | WhatsApp / e-mail text and the eligibility rules. |
| [TIMELINE.md](TIMELINE.md) | Dates and steps from recruitment to analysis. |
| [ETHICS_NOTE.md](ETHICS_NOTE.md) | A note for the project guide on risks, data and approval. |
| [DRY_RUN.md](DRY_RUN.md) | How the full flow is rehearsed with clearly marked test accounts that never reach an analysis. |

## Eligibility

- Currently enrolled student (any year) who has taken or is taking a data structures / algorithms course, or is willing to study DSA for two weeks.
- 18 or older (or the age of majority where they live).
- Not a member of the project team and not someone who helped write the study tests.
- One account per person. Each person takes part once.

## Design in one paragraph

Sign up → consent → 20-question pre-test (form A, 20 minutes, no tutor or quizzes during it) → random assignment to **adaptive** or **baseline** (balanced: the smaller group gets the next student) → about two weeks of normal use of Cognexa (both groups get the full app; only the "next best step" suggestions differ) → 20-question post-test (form B, a different set on the same concepts) → done. Practice questions never include test items (DEC-068). The post-test unlocks on a date or N days after enrolment.

## Running it in the app (admin guide)

1. Sign in as an admin. Open **Admin → User study**.
2. Set: assignment `random`, pre-test minutes `20`, post-test unlock (a fixed date, or "N days after enrolment" = 14). Check the funnel panel shows 0 enrolled.
3. Switch the study **on**. Students then see a "Study" card and the consent step on their dashboard.
4. During the study watch the funnel (enrolled, pre-test done, post-test done, withdrawn) and the group counts. Do not change the assignment mode, the test forms or the recommender rules while participants are enrolled.
5. At the end, **Export anonymised CSV** (`cognexa-study-YYYYMMDD.csv`). It has one row per non-withdrawn participant: a salted code (no name or e-mail), group, pre-test, post-test, max score, normalised gain and activity counts.
6. Run the analysis exactly as the plan says (see ANALYSIS_PLAN §9) and keep the raw export under `evaluation/study/<date>/raw/`.

## Data handling

- What is stored: account e-mail and name (needed to sign in, never in the export), test answers and scores, activity counts, the group.
- What is exported: the anonymised CSV only. The export salt stays in the database; a participant code cannot be turned back into a person without database access.
- The export is stored in the repository only after a second look that it holds no e-mail, name or free text. Raw test answers and chat text are not exported.
- Withdrawal on the Study page removes the person from the export from then on; if they ask, the admin deletes their account and data (Admin → Users).
- Keep the study data for the duration of the project and the report, then delete the database rows and the CSV on the guide's instruction.
