# Analysis plan (fixed before any data)

**Written 2026-12-13, before any participant exists.** It is committed to git; the commit that adds it (and the date on it) is the record that it came first. Once recruitment opens, changes are allowed only as dated amendments at the bottom, each with a reason, and never after the export has been looked at. The code that implements it is `evaluation/study_stats.py` (tested on a labelled synthetic fixture); `evaluation/study_analysis.ipynb` is for exploration and figures and does not override this plan.

## 1. Question and hypothesis

Does the adaptive group learn more than the baseline group? Hypothesis H1 (two-sided): the mean normalised gain differs between the groups. There is no hypothesis that the groups are equal; a non-significant result is reported as "no evidence of a difference at this sample size", never as "no effect".

## 2. Design

Two parallel groups, individually randomised on enrolment (balanced random assignment, `pick_group` in `app/study/service.py`: the smaller group gets the next student, ties by coin flip). Pre-test form A, post-test form B, 20 questions each, maximum score 20, auto-graded (short answers graded by the LLM judge against a rubric; their agreement with the answer key is reported by the evaluation, F5). Participants are not blinded to group (they cannot tell they get a different recommender unless they compare); the analyst works from the anonymised export where the group is a column, so the analysis is not blinded either. This is a threat to validity and is stated in the report.

## 3. Primary outcome

Normalised gain per participant (Hake): **g = (post − pre) / (max − pre)**, where max is 20. g is undefined when pre = max (rule E3).

## 4. Primary analysis

- **Test:** Welch's two-sample t-test on g, adaptive versus baseline, two-sided, α = 0.05. This is the single confirmatory test.
- **Robustness (always reported next to it):** Mann–Whitney U on g with the rank-biserial correlation. If the two tests disagree about significance at 0.05, the report says so and treats the result as not robust.
- **Effect size:** Cohen's d with the pooled SD, Hedges' g (small-sample corrected) and a 95% CI for d (Hedges & Olkin standard error), plus the difference in mean g with its Welch 95% CI.
- **Baseline equivalence:** Welch t-test and Cohen's d on the pre-test scores (descriptive; randomisation makes a significant gap chance, and it is reported, not corrected for).
- **Sensitivity:** an ANCOVA of the post-test score on group with the pre-test as covariate (adaptive − baseline, in score points). It is reported beside the primary result and never replaces it.
- **Secondary, exploratory (no correction, labelled as such):** group medians of quizzes taken, tutor questions, recommendations shown / clicked / completed, and active days. Differential attrition: Fisher's exact test on completed versus not completed by group.

No other outcome is tested. No subgroup analysis. Any further analysis is labelled post-hoc.

## 5. Sample size

Target: **64 analysed participants per group** (128 in total). This is the sample for a two-sided test at α = 0.05 with 80% power to detect a **medium effect, d = 0.5** (smallest effect of interest chosen by the team: the conventional "medium" effect, not an estimate from data; for reference, 86 per group would give 90% power, 100 per group 80% power for d = 0.4, and 394 per group would be needed for d = 0.2). The numbers come from the noncentral t distribution (`evaluation/study_stats.power_two_sample`, checked in `test_study_stats.py`: 64 gives power ≥ 0.80, 63 does not).

Recruitment target accounting for dropouts: if about 70% of enrolled students finish both tests, enrol about 92 per group (about 184). The completion rate is a guess until the study shows the real one; it is reported.

## 6. If fewer than 64 per group finish (pilot option)

The study closes on the date in TIMELINE.md whatever the count (no extending the window after looking at results, no peeking). Then:

- **At least 64 analysed per group:** the study is **confirmatory**; §4 applies unchanged.
- **Fewer than 64 per group, but at least 12 per group:** the same tests are run and reported, but the study is labelled **pilot / underpowered**. The report states the real n, the achieved power for d = 0.5, the smallest effect detectable at 80% power for that n, and the effect-size CI. It makes no claim of equivalence, and no p-value is described as confirming the hypothesis. The result is then used to size a larger study (the SD of g from the pilot).
- **Fewer than 12 per group:** no tests are run. The report gives counts, dropouts and descriptive statistics only, and the study is reported as not having reached a usable n.

The threshold of 12 per group is a judgement (fewer participants give a CI too wide to be informative); it is fixed here before data.

## 7. Exclusion rules (all fixed now; none depends on how a participant did on an outcome)

Applied in this order by `apply_exclusions`; each step's count per group is reported.

- **E0, already absent from the export:** participants who withdrew, and anyone who never gave consent.
- **E1:** pre-test or post-test not submitted (the participant has no gain). They are counted as dropouts, shown in the completion table, and not imputed.
- **E2:** max score missing (cannot happen with the forms in the app; kept as a guard).
- **E3:** pre-test equal to the maximum, so g is undefined.
- **E4, test and team accounts:** the project team, the guide and the dry-run accounts (DRY_RUN.md) take no part in the study. The dry run is done on the local stack, never on the live database, so none can appear in the export. If a team or test account is found enrolled on the live site, it is withdrawn (study page → Withdraw) before the export; participant ids that look synthetic (`synthetic*`, `test-*`, `dryrun*`) make the analysis script refuse to run.
- **E5, duplicate people:** if the admin learns that one person made two accounts, only the first enrolment is kept; this is decided from account information before looking at any score, and logged with a date.

There is no exclusion for "low effort", fast test times, extreme scores or outliers. Nothing is imputed, simulated or augmented; the analysis is complete-case and says so.

## 8. Multiplicity and decisions

One confirmatory test, so no multiplicity correction. Secondary and exploratory results carry no claim of significance. A result is "significant" only if the Welch p < 0.05 and the Mann–Whitney p < 0.05 agree; otherwise it is reported as "not robust".

## 9. How the analysis will be run

1. Export the anonymised CSV on the closing date; read the file for e-mail, name or free text (there should be none).
2. Save it unchanged as `evaluation/study/<date>/raw/cognexa-study.csv`.
3. `uv run --project apps/api --group eval python evaluation/study_stats.py evaluation/study/<date>/raw/cognexa-study.csv --out evaluation/study/<date>` writes `results.json` and `results.md`.
4. `evaluation/study/<date>/README.md` quotes those files only. Every number comes from `results.json`.
5. The report states the real n per group, dropouts, the status (confirmatory or pilot), and every deviation from this plan.

## 10. Known limitations to state in the report

Self-selected volunteers from one institution; not blinded; participants may use outside resources; two-week window; tests written by the team with AI help (the question bank is AI-reviewed and signed off by the team, DEC-094); only one post-test, so retention is not measured; no control group without Cognexa (both groups use it).

## Amendments

None so far.
