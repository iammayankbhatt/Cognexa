# Content review (Finish Mode F3)

This document records how Cognexa's DSA content was reviewed before the final evaluation: the 69 concept notes, the question bank, the prerequisite graph and the evaluation test set's gold labels.

**The review was done by an AI (Claude Code, model `claude-opus-5-5`), not by a person.** Under CLAUDE.md §10 and DEC-090 it is recorded as AI review. `reviewed: true` in the content files is reserved for human sign-off, and it is still false everywhere. A human spot-check of a seeded sample is prepared in [review/HUMAN_SPOTCHECK.md](review/HUMAN_SPOTCHECK.md) but has **not been done yet**. Section 6 will hold its results.

Date of the AI review: 2026-12-12.

## 1. Method

**Record format (DEC-090).** Every note (frontmatter) and every question file (top of the file) carries an `ai_review` block with these fields:
- `status`: passed, fixed or flagged
- `reviewer`
- `date`
- `checks`: the checks that were run
- `issues_fixed`: a count
- `open_flags`: one line each, for anything the reviewer was not certain of
- `ai_written`: ids of questions the AI wrote (question files only)

The status follows from the counts and the schema rejects anything else: any open flag makes it flagged, otherwise any fix makes it fixed, otherwise passed. `scripts/validate_content.py` validates the block and prints the totals.

**Notes.** Each of the 69 notes was checked for:
- facts against standard texts (the note's listed sources: CLRS 3rd ed., Sedgewick and Wayne, Skiena, Laaksonen)
- complexity claims
- runnable snippets whose output matches the text (`scripts/run_content_snippets.py`)
- "Builds On" and "Leads To" sections that match `concepts.yaml`
- real common mistakes
- clarity for a second-year student
- the 10-section template

Clear errors were fixed in place. Anything uncertain, mostly unverifiable source citations, became an open flag rather than a guess.

**Questions.** Each question file was checked for:
- exactly one correct option, and a correct answer key (every code-output item was executed)
- diagnosis tags that point at a prerequisite which explains the mistake
- sensible difficulty
- no duplicates
- no overlap between the pre-test and post-test study forms

**Graph.** All 111 `PREREQUISITE_OF` edges were judged, and missing edges were proposed. Nothing was applied: changes wait for a human in [review/graph_proposals.md](review/graph_proposals.md).

**Gold labels.** A separate sub-agent produced independent labels for all 85 test items. It saw only the concept list and the question texts: no labels, no categories and no edges. Disagreements were then adjudicated (section 5).

All source citations to CLRS were standardised on the 3rd edition, which is the edition the chapter and section numbers refer to.

## 2. Results of the AI review

Counts from `validate_content.py --strict` on 2026-12-12:

| Content | Total | Passed | Fixed | Flagged (open questions remain) |
|---|---|---|---|---|
| Notes | 69 | 46 | 16 | 7 |
| Question files | 69 | 53 | 5 | 11 |

"Fixed" counts files where every issue was fixed. Three notes and one question file had fixes and also kept an open flag, so they count as flagged. Across all files, **28 issues were fixed**: 22 in notes and 6 in question files.

### Fixes by type

| Type | Count | Examples |
|---|---|---|
| Wrong source chapter or section | 7 | CLRS chapters numbered from another edition (amortized analysis 16 → 17, disjoint sets 19 → 21, dynamic tables 16.4 → 17.4, asymptotic notation 3.2 → 3.1, time complexity chapter title); Laaksonen section numbers in monotonic stack and sliding window |
| Factual error or imprecision in a note | 15 | Big-O described as "worst case" (it bounds growth and applies to any case); "2-3 trees are B-trees with t = 2"; a wrong selection-sort stability example; merge sort's comparison count; Fenwick block sizes in the intuition; the smallest n for which a 2n segment tree overflows (6, not 5); C++ undefined behaviour described as a guaranteed crash or wrap-around (3 places); CPython frame storage; the cost of big-integer arithmetic in Python; string-concatenation optimisation; the in-place definition; a loop-invariant formula; operator precedence of `&` versus `==` |
| Wrong premise or example in a question | 2 | segment_tree-q03 (n = 5 does not overflow 2n slots, changed to n = 6); two_pointers-q03 (the example did not actually skip the valid pair, changed to [5, 9, 3, 1]) |
| Wrong distractor or distractor explanation | 2 | control_flow-q04 (distractor "n + n" was the same value as distractor "2n"; replaced with n(n - 1)/2); discrete_math_basics-q01 (why_wrong called 32 "1024 divided by 32"; it is the square root of 1,024) |
| Ambiguous prompt | 2 | level_order_traversal-q04 (the prompt gave away the fix); strings (did not say "worst case" and ignored CPython's optimisation) |

The same error was also found and fixed in test item ts-043 during the gold-label check: n = 5 does not overflow a 2n segment tree, so the question now says 6 elements.

### Open flags (for a human to decide)

There are 18 open flags: 7 on notes and 11 on question files. They are listed in each file's `ai_review.open_flags` and summarised here.

- **Unverifiable or wrong source citations (7 notes):**
  - backtracking (Kleinberg and Tardos ch. 8)
  - expression_evaluation (shunting-yard attributed to Knuth §2.2.1)
  - linear_search (Sedgewick §1.1 should probably be §3.1)
  - monotonic_stack (CLRS clause)
  - prefix_sums (a wrong CLRS chapter)
  - segment_tree (CLRS interval trees are a different structure)
  - sliding_window (Sedgewick §1.4)

  Every one of these notes keeps at least one checked source. The flagged line should be corrected or dropped by someone with the books.
- **Diagnosis tags that may not explain the mistake (11 question files):**
  - arrays, control_flow, elementary_sorts, functions, hash_functions, non_comparison_sorts, priority_queue_adt, queue, quick_sort, sorting_lower_bound, stack

  Most of these tag a basic prerequisite (often `arrays`) on a misconception that is about the concept itself. Changing a tag changes what the diagnosis recommends, so the decision is left to a human.

### New questions

There are 40 new practice questions: 2 for each of the 20 study-form concepts. They are listed in each file's `ai_review.ai_written`, follow the existing schema and pass validation. The answers to all 16 new code-output questions were verified by running the code. The bank now has 592 questions.

## 3. Graph review

Every edge was judged from the point of view of the explanation: "would an explanation of B use A?"

| Verdict | Edges |
|---|---|
| Necessary | 102 |
| Borderline, keep | 9 |
| Not necessary | 0 |

Six proposals were written, each checked to keep the graph a DAG:

| Proposal | Recommendation |
|---|---|
| P1: add `space_complexity` before DP and merge sort | Approve |
| P2: deque prerequisite | Reject |
| P3: move the sorting-lower-bound prerequisite from `tree_basics` to `binary_tree` | Approve |
| P4, P5, P6 | Optional |

Item 32 is settled: the five prerequisite edges kept by BUG-042 are correct, and the removed related links stay removed. Details and reasons are in [review/graph_proposals.md](review/graph_proposals.md). **No proposal has been applied.**

## 4. Gold-label independent check

Run: `evaluation/reports/20261212-gold-label-check/`. It contains:
- the manifest
- the annotator's input, task prompt and raw output in `raw/`
- per-item rows
- `summary.md`

Annotator: a Claude Code sub-agent, model `claude-opus-5-5`, blind to labels, categories and edges. **This is an LLM consistency check, not a human annotation.** It labelled all 85 items, with no failures.

Each item's label is the set of concept ids. "Exact" means the same set, and Cohen's kappa treats each set as one category. Values are from `summary.json`:

| Scope | Field | n | Exact agreement | Cohen's kappa |
|---|---|---|---|---|
| All items | gold concepts | 85 | 0.929 | 0.927 |
| All items | gold prerequisites | 85 | 0.835 | 0.662 |
| unnamed_prerequisite items | gold concepts | 27 | 0.889 | 0.884 |
| unnamed_prerequisite items | gold prerequisites | 27 | 0.593 | 0.566 |

**Reading.** The two raters agree closely on what each question is about. They agree much less on the hidden prerequisite. In 8 of the 27 unnamed-prerequisite items the annotator chose no prerequisite at all, judging the symptom to be part of the concept itself. Examples are Dijkstra failing on a negative edge (original: greedy) and a cycle check confusing visited with in-progress (original: DFS). This is the expected weak point of the measure: whether a symptom "belongs to" the concept or to a prerequisite is a judgement call. The prerequisite-recall results in the evaluation should be read with that in mind.

## 5. Adjudication

All 17 items with any disagreement were adjudicated by Claude Code (AI), each with a written reason. The reasons are in `adjudication.jsonl`.

| Decision | Items |
|---|---|
| Keep the original label | 13: ts-026, 028, 029, 030, 037, 039, 040, 041, 042, 043, 049, 055, 071 |
| Update the label | 4 |

The four updates:

| Item | Change | Why |
|---|---|---|
| ts-047 | Concepts + `bst` | Why sorted insertions build a chain is BST behaviour |
| ts-064 | Concepts + `call_stack` | Recursive versus explicit-stack traversal hinges on the call stack |
| ts-072 | Concepts + `bst` | Inorder is sorted only for a BST |
| ts-075 | Concepts + `call_stack` | Recursion's memory is its stack frames |

The original file is kept as `data/subjects/dsa/eval/testset.v1.jsonl`.

Two points about the adjudication:
- In ts-064, ts-072 and ts-075 the annotator put the missing concept under prerequisites. These items are multi-concept or misconception items, which carry every needed concept in `gold_concepts` by design, so the concept was added there.
- Where the annotator's prerequisite would have pointed against a graph edge, the original was kept: ts-026 (amortized analysis comes after dynamic arrays) and ts-039 (call stack comes after stack and heap memory).

Known weakness kept: in ts-037 the question says "plain recursive function", so its prerequisite (recursion) is partly named. The validator only matches "recursion", not "recursive", so it did not catch this. The item was kept as written rather than rewritten after the measurement.

Content fix found during adjudication: ts-043 described an overflow at n = 5 that does not happen. Question and reference were corrected to n = 6, which needs index 13 when there are only 12 slots. This is a text fix; the labels are unchanged.

## 6. Human spot-check

[review/HUMAN_SPOTCHECK.md](review/HUMAN_SPOTCHECK.md) was generated by `scripts/make_human_spotcheck.py --seed 2026`. The sample is:
- 10 of 69 notes
- 50 of 592 questions (3 of them AI-written)
- 15 of 111 edges
- all 27 unnamed-prerequisite labels, after adjudication

**Status: not yet done.** When the team returns the sheet, the agreement rates go here. `reviewed: true` is set only on the items a person ticked, and every disagreement is fixed or recorded.

## 7. Limits

- The review was done by an AI. It can share blind spots with the model that wrote much of the content, and it could not open the cited books, so source citations were checked from memory and flagged when uncertain.
- The independent annotator is the same model family as the reviewer and the adjudicator. The kappa values measure consistency between two LLM passes, not agreement with human experts.
- The adjudicator had seen the original labels and the graph. Most adjudications kept the original (13 of 17), which may reflect that exposure.
- Only the human spot-check can turn any of this into human-reviewed content. Until it is done, every claim about content quality in the report must say "AI-reviewed".
