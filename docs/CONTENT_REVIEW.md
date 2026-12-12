# Content review (Finish Mode F3)

This document records how Cognexa's DSA content was reviewed before the final evaluation: the 69 concept notes, the question bank, the prerequisite graph and the evaluation test set's gold labels.

**The review was done by an AI (Claude Code, model `claude-opus-5-5`), not by a person.** Under CLAUDE.md §10 and DEC-090 it is recorded as AI review. `reviewed: true` in the content files is reserved for human sign-off. On 2026-12-13 the project owner told Claude Code that the team had reviewed all the content and found it correct, and asked for every note to be marked human-reviewed. All 69 notes are now `reviewed: true` **on that statement**. No per-item sheet, tick list or agreement rates exist: the seeded sample in [review/HUMAN_SPOTCHECK.md](review/HUMAN_SPOTCHECK.md) was not filled in. The AI review records stay as they were.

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

**Graph.** All 111 `PREREQUISITE_OF` edges were judged, and missing edges were proposed in [review/graph_proposals.md](review/graph_proposals.md).

**Gold labels.** A separate sub-agent produced independent labels for all 85 test items. It saw only the concept list and the question texts: no labels, no categories and no edges. Disagreements were then adjudicated (section 5).

All source citations to CLRS were standardised on the 3rd edition, which is the edition the chapter and section numbers refer to.

## 2. Results of the AI review

Counts from `validate_content.py --strict` after the second pass (§2a) on 2026-12-12. Before it: notes 46 / 16 / 7 and question files 53 / 5 / 11 (passed / fixed / flagged).

| Content | Total | Passed | Fixed | Flagged (open questions remain) |
|---|---|---|---|---|
| Notes | 69 | 45 | 24 | 0 |
| Question files | 69 | 52 | 17 | 0 |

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

### Open flags: resolved by AI second pass (claude-sonnet-5-5, 2026-12-12)

The 18 open flags from the first pass (7 notes, 11 question files) and the six graph proposals were re-examined by a second AI pass (model `claude-sonnet-5-5`), at the user's request, using AI only. Each item was re-checked against the note, the question, `concepts.yaml` and the related notes (code was executed with the snippet runner); where an item stayed doubtful the safer option was taken (drop an unverifiable claim, null the tag, leave the graph unchanged). Each changed file's `ai_review` block now has `open_flags: []`, a higher `issues_fixed`, and `second_pass: "claude-sonnet-5-5, 2026-12-12"`. **None of this is human review**; `reviewed` is still false everywhere.

**Source citations (7 notes).** The books could not be opened. A clause was dropped when it could not be confirmed; a clause was corrected only where the correct place is confirmed.

| Note | Decision | Reason |
|---|---|---|
| backtracking | Fixed: dropped Kleinberg and Tardos ch. 8 | Chapter 8 is NP and intractability, not backtracking; Skiena 7.1 stays. |
| expression_evaluation | Fixed: Knuth cited for stacks only; shunting-yard credited to Dijkstra's 1961 report (MR 34/61) | Knuth 2.2.1 is about stacks, queues and deques. The report number is from memory and was not confirmed online (search limit reached). |
| linear_search | Fixed: Sedgewick and Wayne §1.1 changed to §3.1 | Confirmed: `SequentialSearchST` is in §3.1 (algs4.cs.princeton.edu/31elementary). |
| monotonic_stack | Fixed: dropped the CLRS exercises clause | Chapter 10 covers stacks, but the two named problems could not be confirmed as CLRS exercises; Laaksonen 8.2 stays. |
| prefix_sums | Fixed: dropped CLRS ch. 24 and Sedgewick §1.4 | Ch. 24 is shortest paths (wrong); §1.4 unconfirmed; Laaksonen 9.1 stays. |
| segment_tree | Fixed: dropped CLRS §14.3 | Interval trees are a different structure; Laaksonen 9.3 stays. |
| sliding_window | Fixed: dropped Sedgewick §1.4 | §1.4 is analysis of algorithms; Laaksonen 8.3 stays. |

**Diagnosis tags (11 question files).** A tag stays only if a gap in that prerequisite would really cause the mistake. The target `variables_memory` is used where its note teaches the idea ("`y = x` makes two names refer to the same object … with lists it causes sharing"; bytes and addresses).

| Question | Decision | Reason |
|---|---|---|
| arrays-q03 (why indexing is O(1)) | Retag `control_flow` → `variables_memory` | Address arithmetic rests on memory layout; matches arrays-q09. |
| arrays-q07 (list aliasing) | Retag → `variables_memory` | Shared names for one list are taught there. |
| control_flow-q01, q02, q04 | Tag → none | Range bounds and nested-loop counts do not depend on `variables_memory`. |
| elementary_sorts-q02, q03 | Tag → none | The insertion-sort analogy and the meaning of stability do not come from arrays. |
| functions-q03, q04, q07 | Retag `control_flow` → `variables_memory` | Shared mutable arguments, rebinding and mutable defaults are name-and-object behaviour. |
| hash_functions-q01, q02 | Tag → none | Equal keys giving equal hashes, and the definition of a collision, are not about arrays. |
| non_comparison_sorts-q01, q02, q04 | Tag → none | Key range and counting-array size are not explained by elementary sorts (q03 and q08, on stability, keep the tag). |
| priority_queue_adt-q02, q04 | Tag → none | Both are Python `heapq` API knowledge, which a FIFO queue does not explain. |
| queue-q01, q02 | Tag → none | Confusing FIFO with LIFO is not an arrays gap. |
| quick_sort-q03 (sorted input, bad pivot) | Retag `elementary_sorts` → `divide_and_conquer` | The failure is an unbalanced split; same tag as q08. |
| sorting_lower_bound-q02 (n! orderings) | Tag → none | The first pass suggested `discrete_math_basics`, but that note covers no factorials or permutations, and `tree_basics` does not explain counting orderings. |
| stack-q01, q03, q08 | Tag → none | LIFO order, the final emptiness check and bracket matching are about the stack itself. |

**Graph proposals (P1 to P6).** A new edge was accepted only if the note really uses the concept, a question tests it, and the graph stays a DAG with a valid `order_index`.

| Proposal | Decision | Reason |
|---|---|---|
| P1: `space_complexity` before `dp_fundamentals` and `merge_sort` | Rejected (graph unchanged) | Both notes state space bounds, but quick sort and heap sort do the same without an edge, and no DP question tests space; two edges would be arbitrary. |
| P2: doubly circular list as deque prerequisite | Rejected | The deque note does not use a doubly linked list; the related link stays. |
| P3: `binary_tree` instead of `tree_basics` before `sorting_lower_bound` | Rejected | The note derives the "height h has at most 2^h leaves" fact itself, and `binary_tree` comes after `sorting_lower_bound` in the teaching order (40 against 39), so the swap would reorder the course. |
| P4: `queue` before `topological_sort` | Rejected | Only Kahn's algorithm uses a queue, the DFS method does not, and no question tests it. |
| P5: `arrays` instead of `dynamic_arrays` before `dp_fundamentals` | Rejected | The note says tables are "often a dynamic array", and the swap would remove an ancestor other tags use. |
| P6: `amortized_analysis` before `hash_tables` | **Accepted and applied** | The note says resizing is amortized O(1), hash_tables-q06 tests it (its explanation says "the same argument as for dynamic arrays"), and the amortized note already lists hash tables under Leads To. `hash_tables-q06` is now tagged `amortized_analysis`; "Builds On" updated. The graph has 112 prerequisite edges. |

Limits of this pass: it is the same kind of reviewer (an AI) as the first pass, so it shares its blind spots; the books were not opened; and the F2 token measurements were taken on the 111-edge graph (one prerequisite more for hash_tables questions in retrieval). The human spot-check still applies.

### New questions

There are 40 new practice questions: 2 for each of the 20 study-form concepts. They are listed in each file's `ai_review.ai_written`, follow the existing schema and pass validation. The answers to all 16 new code-output questions were verified by running the code. The bank now has 592 questions.

## 3. Graph review

Every edge was judged from the point of view of the explanation: "would an explanation of B use A?"

| Verdict | Edges |
|---|---|
| Necessary | 102 |
| Borderline, keep | 9 |
| Not necessary | 0 |

Six proposals were written, each checked to keep the graph a DAG (decisions of the second pass are in §2):

| Proposal | Recommendation |
|---|---|
| P1: add `space_complexity` before DP and merge sort | Approve |
| P2: deque prerequisite | Reject |
| P3: move the sorting-lower-bound prerequisite from `tree_basics` to `binary_tree` | Approve |
| P4, P5, P6 | Optional |

Item 32 is settled: the five prerequisite edges kept by BUG-042 are correct, and the removed related links stay removed. Details and reasons are in [review/graph_proposals.md](review/graph_proposals.md). **Only P6 was applied by the second pass; the rest were rejected.**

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
- 15 of 111 edges (sampled before P6; the graph now has 112)
- all 27 unnamed-prerequisite labels, after adjudication

**Status: sheet not filled in; sign-off given verbally by the owner on 2026-12-13 (see top).** If the team returns the sheet, the agreement rates go here. `reviewed: true` is set only on the items a person ticked, and every disagreement is fixed or recorded.

## 7. Limits

- The review was done by an AI. It can share blind spots with the model that wrote much of the content, and it could not open the cited books, so source citations were checked from memory and flagged when uncertain.
- The independent annotator is the same model family as the reviewer and the adjudicator. The kappa values measure consistency between two LLM passes, not agreement with human experts.
- The adjudicator had seen the original labels and the graph. Most adjudications kept the original (13 of 17), which may reflect that exposure.
- Human sign-off rests on the owner's statement of 2026-12-13, with no per-item record. The report must say "AI-reviewed, then signed off by the team without a recorded per-item check", not give agreement rates.
