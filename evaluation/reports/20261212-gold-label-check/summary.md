# Gold-label independent check: 20261212-gold-label-check

Annotator: Claude Code general-purpose sub-agent, model claude-opus-5-5, blind to labels, categories and edges (an LLM, not a human).
Items: 85. Failed items: 0.

Exact = the same set of concept ids. Kappa is Cohen's kappa on the set as one label.

| Scope | Field | n | Exact agreement | Any overlap | Mean Jaccard | Cohen's kappa |
|---|---|---|---|---|---|---|
| All items | concepts | 85 | 0.929 | 0.965 | 0.945 | 0.927 |
| All items | prerequisites | 85 | 0.835 | 0.835 | 0.835 | 0.662 |
| unnamed_prerequisite | concepts | 27 | 0.889 | 0.889 | 0.889 | 0.884 |
| unnamed_prerequisite | prerequisites | 27 | 0.593 | 0.593 | 0.593 | 0.566 |
| category: direct | concepts | 22 | 1.000 | 1.000 | 1.000 | 1.000 |
| category: direct | prerequisites | 22 | 1.000 | 1.000 | 1.000 | n/a |
| category: misconception | concepts | 13 | 0.923 | 1.000 | 0.962 | 0.916 |
| category: misconception | prerequisites | 13 | 0.846 | 0.846 | 0.846 | 0.000 |
| category: multi_concept | concepts | 15 | 0.867 | 1.000 | 0.922 | 0.858 |
| category: multi_concept | prerequisites | 15 | 0.933 | 0.933 | 0.933 | 0.000 |
| category: off_topic | concepts | 8 | 1.000 | 1.000 | 1.000 | n/a |
| category: off_topic | prerequisites | 8 | 1.000 | 1.000 | 1.000 | n/a |
| category: unnamed_prerequisite | concepts | 27 | 0.889 | 0.889 | 0.889 | 0.884 |
| category: unnamed_prerequisite | prerequisites | 27 | 0.593 | 0.593 | 0.593 | 0.566 |

## Disagreements (17)

| id | category | field | original | annotator | annotator's reason |
|---|---|---|---|---|---|
| ts-026 | unnamed_prerequisite | concepts | amortized_analysis | dynamic_arrays | Python list append cost is explained by amortized analysis of resizing. |
| ts-026 | unnamed_prerequisite | prerequisites | dynamic_arrays | amortized_analysis | Python list append cost is explained by amortized analysis of resizing. |
| ts-028 | unnamed_prerequisite | prerequisites | greedy | - | Misunderstanding is about Dijkstra's non-negative weight assumption itself. |
| ts-029 | unnamed_prerequisite | prerequisites | binary_heap | priority_queue_adt | Speedup needs a priority queue to find the closest vertex, which is not named. |
| ts-030 | unnamed_prerequisite | prerequisites | divide_and_conquer | - | Bad pivot choice on sorted input is a quick sort issue itself. |
| ts-037 | unnamed_prerequisite | prerequisites | recursion | - | Exponential time from overlapping subproblems, fixed by memoization/DP. |
| ts-039 | unnamed_prerequisite | concepts | stack_heap_memory | pointers_references | The local's stack frame is popped on return, leaving a dangling reference. |
| ts-039 | unnamed_prerequisite | prerequisites | functions | call_stack | The local's stack frame is popped on return, leaving a dangling reference. |
| ts-040 | unnamed_prerequisite | prerequisites | tree_basics | - | Long chains are fixed by union by rank and path compression, part of DSU itself. |
| ts-041 | unnamed_prerequisite | prerequisites | dfs | - | DFS finish order must be reversed; this is about topological sort itself. |
| ts-042 | unnamed_prerequisite | prerequisites | dfs | - | Confusing visited with on-stack (DFS colours) is the cycle detection concept itself. |
| ts-043 | unnamed_prerequisite | prerequisites | binary_tree | - | Segment tree array must be sized about 4n for non-powers of two. |
| ts-047 | unnamed_prerequisite | concepts | dfs_tree_traversals | bst, recursion | Sorted inserts make a degenerate BST whose depth overflows the call stack. |
| ts-049 | unnamed_prerequisite | prerequisites | binary_tree | - | Sorted inserts degenerate the BST into a list; about BST height itself. |
| ts-055 | multi_concept | concepts | binary_heap, disjoint_set_union, minimum_spanning_tree | minimum_spanning_tree | Kruskal and Prim are both covered by the MST concept. |
| ts-064 | multi_concept | concepts | dfs_tree_traversals, stack | dfs_tree_traversals | Recursive vs explicit-stack traversal hinges on the implicit call stack. |
| ts-064 | multi_concept | prerequisites | - | call_stack | Recursive vs explicit-stack traversal hinges on the implicit call stack. |
| ts-071 | misconception | concepts | asymptotic_notation | asymptotic_notation, time_complexity | Big-O describes growth, hiding constants and small-n behaviour. |
| ts-072 | misconception | prerequisites | - | bst | Inorder gives sorted output only when the tree has the BST property. |
| ts-075 | misconception | prerequisites | - | call_stack | Each recursive call adds a stack frame, using extra memory. |
