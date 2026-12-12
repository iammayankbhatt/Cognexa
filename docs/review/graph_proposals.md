# Graph review: edge judgements and proposals (F3 step 3)

Reviewer: Claude Code (claude-opus-5-5), AI review, 2026-12-12. **Update 2026-12-12 (AI second pass, claude-sonnet-5-5):** P6 was accepted and applied; P1 to P5 were rejected (reasons in `docs/CONTENT_REVIEW.md` §2). Item 32 stands. The decisions are AI-only, not human approval. Original text follows. Nothing else in this file has been applied to `data/subjects/dsa/concepts.yaml`. Each proposal below needs a human decision. After approval, apply it with the admin edge editor or by editing `concepts.yaml`, then run `validate_graph.py` and `validate_content.py --strict`, and re-seed.

Convention: `A -> B` means A is a prerequisite of B (`(A)-[:PREREQUISITE_OF]->(B)`).

## Summary

- Edges judged: 111. Necessary: 102. Borderline (keep): 9. Not necessary: 0.
- No edge was judged clearly unnecessary. The borderline edges are defensible for this course's teaching order, and each has a reason in the table.
- Six proposals (P1 to P6) and the settlement of item 32 follow. Every proposal keeps the graph a DAG; I checked each against the current ancestors.
- Applying any edge change also means editing the target note's "Builds On" section. `validate_content.py` requires "Builds On" to name every prerequisite. Some diagnosis tags also depend on the edges, as noted under each proposal.

## Proposals

| # | Change | Recommendation | Rationale | Also update |
|---|---|---|---|---|
| P1 | Add `space_complexity -> dp_fundamentals` and `space_complexity -> merge_sort` | Approve | `space_complexity` is the only concept with no dependents, although DP's table size and row-reduction trick and merge sort's O(n) buffer are space arguments. | "Builds On" of dp_fundamentals and merge_sort |
| P2 | Upgrade the related link `doubly_circular_linked_list` / `deque_circular_queue` to a prerequisite | Reject (keep related) | The deque note teaches the circular buffer, which is array-based; the doubly linked deque is one option, not a requirement. | none |
| P3 | Replace `tree_basics -> sorting_lower_bound` with `binary_tree -> sorting_lower_bound` | Approve | The proof uses the binary-tree fact that a tree of height h has at most 2^h leaves. tree_basics stays an ancestor, so the tree_basics diagnosis tags on q02, q03 and q08 remain valid. | "Builds On" of sorting_lower_bound |
| P4 | Add `queue -> topological_sort` | Optional | Kahn's algorithm, taught in the note, is driven by a FIFO queue of in-degree-zero vertices; today `queue` is not an ancestor of topological_sort. | "Builds On" of topological_sort |
| P5 | Replace `dynamic_arrays -> dp_fundamentals` with `arrays -> dp_fundamentals` | Optional | DP tables need fixed arrays, not resizing. | dp_fundamentals-q04 diagnoses `dynamic_arrays` and would need `arrays`; "Builds On" of dp_fundamentals |
| P6 | Add `amortized_analysis -> hash_tables` | Optional | Hash-table resizing is argued as amortized O(1) (note and hash_tables-q06). | "Builds On" of hash_tables |

## Item 32: the five related links removed by BUG-042

BUG-042 found five pairs that had both a prerequisite edge and a related link. The related links were removed and the prerequisites kept. I reviewed each pair.

| Pair | Kept edge | Verdict |
|---|---|---|
| recursion / backtracking | `recursion -> backtracking` | Correct: backtracking is recursion with undo. |
| recursion / divide_and_conquer | `recursion -> divide_and_conquer` | Correct: every divide-and-conquer algorithm is recursive. |
| priority_queue_adt / binary_heap | `priority_queue_adt -> binary_heap` | Correct: the ADT comes before its implementation. |
| binary_search / bst | `binary_search -> bst` | Correct: BST search is binary search on a linked structure. |
| dijkstra / bellman_ford | `dijkstra -> bellman_ford` | Borderline but keep: the note presents Bellman-Ford as the answer to Dijkstra's limit. |

Recommendation: keep the removal. A pair needs one relation, and the prerequisite is the stronger one in all five cases. No related link should be restored. Item 32 is settled unless the reviewer disagrees.

## Every edge

| # | Cluster (target) | Edge | Verdict | Rationale |
|---|---|---|---|---|
| 1 | foundations | `variables_memory` -> `control_flow` | necessary | Loops and conditions read and update variables. |
| 2 | foundations | `control_flow` -> `functions` | necessary | A function body is sequenced control flow; calls transfer control. |
| 3 | foundations | `control_flow` -> `arrays` | necessary | Arrays are processed with index loops. |
| 4 | foundations | `arrays` -> `strings` | necessary | Strings are indexed character sequences; slicing and bounds come from arrays. |
| 5 | foundations | `variables_memory` -> `pointers_references` | necessary | A reference is a variable that holds where a value lives. |
| 6 | foundations | `pointers_references` -> `stack_heap_memory` | necessary | Heap objects are reached only through references. |
| 7 | foundations | `functions` -> `stack_heap_memory` | necessary | Stack frames exist per function call. |
| 8 | foundations | `functions` -> `call_stack` | necessary | The call stack is the record of active function calls. |
| 9 | foundations | `stack_heap_memory` -> `call_stack` | necessary | Frames live in stack memory; overflow is a stack-memory limit. |
| 10 | foundations | `variables_memory` -> `bit_manipulation` | necessary | Fixed-width binary representation of integers is a memory-level idea. |
| 11 | foundations | `call_stack` -> `recursion` | necessary | Recursion is explained by frames being pushed and popped. |
| 12 | complexity | `control_flow` -> `time_complexity` | necessary | Counting work means counting loop iterations. |
| 13 | complexity | `discrete_math_basics` -> `time_complexity` | necessary | Sums and logarithms give the step counts. |
| 14 | complexity | `time_complexity` -> `asymptotic_notation` | necessary | O, Omega and Theta formalise the growth rates introduced informally. |
| 15 | complexity | `time_complexity` -> `space_complexity` | necessary | Space analysis reuses the counting method and growth classes. |
| 16 | complexity | `stack_heap_memory` -> `space_complexity` | necessary | Auxiliary space includes stack frames and heap allocations. |
| 17 | complexity | `recursion` -> `recurrence_relations` | necessary | A recurrence describes the cost of a recursive call tree. |
| 18 | complexity | `asymptotic_notation` -> `recurrence_relations` | necessary | Solutions are stated in Theta notation (Master Theorem). |
| 19 | complexity | `asymptotic_notation` -> `amortized_analysis` | necessary | Amortized bounds are asymptotic bounds over a sequence. |
| 20 | complexity | `dynamic_arrays` -> `amortized_analysis` | necessary | Doubling arrays are the worked example the whole note uses. |
| 21 | linear | `arrays` -> `dynamic_arrays` | necessary | A dynamic array wraps a fixed array and copies it on growth. |
| 22 | linear | `pointers_references` -> `dynamic_arrays` | borderline (keep) | Only needed for the C++ point that reallocation invalidates pointers and iterators; the main idea needs only arrays. |
| 23 | linear | `time_complexity` -> `dynamic_arrays` | necessary | The note compares O(1) append with O(n) copying. |
| 24 | linear | `pointers_references` -> `singly_linked_list` | necessary | Nodes are joined by references. |
| 25 | linear | `stack_heap_memory` -> `singly_linked_list` | borderline (keep) | Helps to know nodes live on the heap, but traversal and insertion can be learned without it. |
| 26 | linear | `singly_linked_list` -> `doubly_circular_linked_list` | necessary | Adds a back reference and wrap-around to the singly linked node. |
| 27 | linear | `arrays` -> `stack` | necessary | The array-backed stack is one of the two implementations taught. |
| 28 | linear | `singly_linked_list` -> `stack` | necessary | The linked stack (push and pop at the head) is the other implementation. |
| 29 | linear | `arrays` -> `queue` | necessary | The array and circular-buffer queue relies on index arithmetic. |
| 30 | linear | `singly_linked_list` -> `queue` | necessary | The linked queue with head and tail references. |
| 31 | linear | `queue` -> `deque_circular_queue` | necessary | A deque generalises the queue to both ends. |
| 32 | linear | `queue` -> `priority_queue_adt` | necessary | The priority queue is defined by contrast with FIFO order. |
| 33 | linear | `stack` -> `expression_evaluation` | necessary | Both algorithms are push and pop on stacks. |
| 34 | linear | `stack` -> `monotonic_stack` | necessary | A stack with an ordering discipline on pushes. |
| 35 | searching_hashing | `arrays` -> `linear_search` | necessary | A scan over array indexes. |
| 36 | searching_hashing | `arrays` -> `binary_search` | necessary | Needs O(1) access to the middle index. |
| 37 | searching_hashing | `time_complexity` -> `binary_search` | necessary | The point of the method is O(log n) versus O(n). |
| 38 | searching_hashing | `arrays` -> `two_pointers` | necessary | Both pointers are array indexes. |
| 39 | searching_hashing | `two_pointers` -> `sliding_window` | necessary | A window is two pointers bounding a region. |
| 40 | searching_hashing | `arrays` -> `prefix_sums` | necessary | A prefix array is built by one array scan and queried by index. |
| 41 | searching_hashing | `arrays` -> `hash_functions` | necessary | The hash value becomes an array index. |
| 42 | searching_hashing | `discrete_math_basics` -> `hash_functions` | necessary | Modular arithmetic maps hashes onto table slots. |
| 43 | searching_hashing | `hash_functions` -> `hash_tables` | necessary | The table is only as good as its hash function. |
| 44 | searching_hashing | `singly_linked_list` -> `hash_tables` | necessary | Separate chaining stores each slot's keys in a linked list. |
| 45 | searching_hashing | `hash_tables` -> `hash_sets_maps` | necessary | Sets and maps are the programmer-facing hash tables. |
| 46 | sorting | `arrays` -> `elementary_sorts` | necessary | Swaps and shifts inside an array. |
| 47 | sorting | `time_complexity` -> `elementary_sorts` | necessary | The quadratic cost is the central lesson. |
| 48 | sorting | `recursion` -> `divide_and_conquer` | necessary | Every divide-and-conquer algorithm is recursive. |
| 49 | sorting | `recurrence_relations` -> `divide_and_conquer` | necessary | T(n) = aT(n/b) + f(n) analyses each design. |
| 50 | sorting | `divide_and_conquer` -> `merge_sort` | necessary | The canonical divide-and-conquer sort. |
| 51 | sorting | `elementary_sorts` -> `merge_sort` | borderline (keep) | Used for stability and the insertion-sort cutoff; merge sort itself can be learned without it. |
| 52 | sorting | `divide_and_conquer` -> `quick_sort` | necessary | Partition is the divide step. |
| 53 | sorting | `elementary_sorts` -> `quick_sort` | necessary | Stability and in-place sorting are defined there; small subarrays use insertion sort. |
| 54 | sorting | `binary_heap` -> `heap_sort` | necessary | Heap sort runs on an array max-heap. |
| 55 | sorting | `elementary_sorts` -> `heap_sort` | necessary | Heap sort is selection sort with an O(log n) selection. |
| 56 | sorting | `elementary_sorts` -> `non_comparison_sorts` | necessary | Radix sort needs a stable per-digit sort. |
| 57 | sorting | `elementary_sorts` -> `sorting_lower_bound` | necessary | The question is whether anything beats the comparison sorts seen so far. |
| 58 | sorting | `asymptotic_notation` -> `sorting_lower_bound` | necessary | The result is an Omega bound. |
| 59 | sorting | `tree_basics` -> `sorting_lower_bound` | borderline (keep) | Correct but imprecise: the proof uses the binary-tree fact that height h allows at most 2^h leaves (see proposal P3). |
| 60 | trees | `singly_linked_list` -> `tree_basics` | necessary | A tree node is a linked node with several next references. |
| 61 | trees | `tree_basics` -> `binary_tree` | necessary | Binary trees restrict the general tree vocabulary. |
| 62 | trees | `binary_tree` -> `dfs_tree_traversals` | necessary | Pre/in/post-order are defined by the left and right children. |
| 63 | trees | `recursion` -> `dfs_tree_traversals` | necessary | The traversals are recursive by definition. |
| 64 | trees | `binary_tree` -> `level_order_traversal` | necessary | Visits a binary tree level by level. |
| 65 | trees | `queue` -> `level_order_traversal` | necessary | FIFO order is the whole mechanism. |
| 66 | trees | `binary_tree` -> `bst` | necessary | A BST is a binary tree with an ordering rule. |
| 67 | trees | `binary_search` -> `bst` | necessary | The BST search path is binary search on a linked structure. |
| 68 | trees | `binary_tree` -> `binary_heap` | necessary | A heap is a complete binary tree in an array. |
| 69 | trees | `priority_queue_adt` -> `binary_heap` | necessary | The heap implements the priority queue ADT. |
| 70 | trees | `bst` -> `avl_tree` | necessary | An AVL tree is a BST with a balance rule. |
| 71 | trees | `avl_tree` -> `red_black_tree` | borderline (keep) | Rotations are what is reused; CLRS teaches red-black trees straight after BSTs. Keeping AVL first matches the course order. |
| 72 | trees | `bst` -> `b_tree` | necessary | Generalises the sorted-key search to many keys per node. |
| 73 | trees | `tree_basics` -> `trie` | necessary | A trie is a rooted tree; depth equals prefix length. |
| 74 | trees | `strings` -> `trie` | necessary | Works character by character on strings. |
| 75 | trees | `dfs_tree_traversals` -> `segment_tree` | necessary | Build is postorder; queries are guided depth-first walks. |
| 76 | trees | `prefix_sums` -> `segment_tree` | necessary | The motivation is range sums that must also support updates. |
| 77 | trees | `divide_and_conquer` -> `segment_tree` | necessary | Each node splits its range in halves and combines. |
| 78 | trees | `prefix_sums` -> `fenwick_tree` | necessary | Answers the same prefix-sum query under updates. |
| 79 | trees | `bit_manipulation` -> `fenwick_tree` | necessary | The structure is driven by i & -i. |
| 80 | trees | `tree_basics` -> `disjoint_set_union` | necessary | Sets are rooted trees in a parent array. |
| 81 | trees | `amortized_analysis` -> `disjoint_set_union` | necessary | The near-constant bound is amortized. |
| 82 | graphs | `arrays` -> `graph_representation` | necessary | Adjacency matrix and vertex-indexed lists are arrays. |
| 83 | graphs | `singly_linked_list` -> `graph_representation` | borderline (keep) | Historical adjacency-list form; today the lists are dynamic arrays. Harmless to keep. |
| 84 | graphs | `graph_representation` -> `bfs` | necessary | BFS walks adjacency lists; O(V + E) depends on them. |
| 85 | graphs | `queue` -> `bfs` | necessary | FIFO order produces the layers. |
| 86 | graphs | `graph_representation` -> `dfs` | necessary | DFS walks adjacency lists. |
| 87 | graphs | `recursion` -> `dfs` | necessary | The natural DFS is recursive. |
| 88 | graphs | `stack` -> `dfs` | necessary | The iterative DFS uses an explicit stack. |
| 89 | graphs | `dfs` -> `topological_sort` | necessary | The DFS method uses finish times. |
| 90 | graphs | `dfs` -> `cycle_detection` | necessary | Back edges found by DFS signal cycles. |
| 91 | graphs | `dfs` -> `connectivity_scc` | necessary | Kosaraju and Tarjan are DFS-based. |
| 92 | graphs | `bfs` -> `dijkstra` | necessary | Dijkstra is BFS with a priority-ordered frontier. |
| 93 | graphs | `binary_heap` -> `dijkstra` | necessary | The heap gives the closest unsettled vertex. |
| 94 | graphs | `greedy` -> `dijkstra` | necessary | Correctness is a greedy-choice argument. |
| 95 | graphs | `graph_representation` -> `bellman_ford` | necessary | Consumes the edge list. |
| 96 | graphs | `dijkstra` -> `bellman_ford` | borderline (keep) | Shares relaxation and is motivated as the case Dijkstra cannot handle; CLRS teaches it first, so the order is a teaching choice (item 32). |
| 97 | graphs | `graph_representation` -> `floyd_warshall` | necessary | Works on the adjacency/distance matrix. |
| 98 | graphs | `dp_fundamentals` -> `floyd_warshall` | necessary | A textbook tabulation over allowed intermediates. |
| 99 | graphs | `graph_representation` -> `minimum_spanning_tree` | necessary | Kruskal uses an edge list, Prim adjacency lists. |
| 100 | graphs | `disjoint_set_union` -> `minimum_spanning_tree` | necessary | Kruskal's cycle test. |
| 101 | graphs | `binary_heap` -> `minimum_spanning_tree` | necessary | Prim's cheapest crossing edge. |
| 102 | graphs | `greedy` -> `minimum_spanning_tree` | necessary | Both algorithms are greedy, justified by the cut property. |
| 103 | paradigms | `recursion` -> `backtracking` | necessary | Each choice is a recursive call; return is the undo. |
| 104 | paradigms | `elementary_sorts` -> `greedy` | borderline (keep) | Greedy algorithms usually start with a sort, but any sort (or the library sort) will do; the stability point is minor. |
| 105 | paradigms | `recursion` -> `dp_fundamentals` | necessary | Memoization is recursion plus a cache. |
| 106 | paradigms | `dynamic_arrays` -> `dp_fundamentals` | borderline (keep) | Tables need plain arrays, not resizing. Kept because dp_fundamentals-q04 diagnoses this prerequisite (see P5). |
| 107 | paradigms | `dp_fundamentals` -> `dp_classic` | necessary | Applies the state/recurrence/table method. |
| 108 | paradigms | `strings` -> `string_matching` | necessary | Character indexing and O(m) comparisons. |
| 109 | paradigms | `hash_functions` -> `string_matching` | necessary | Rabin-Karp's rolling polynomial hash. |
| 110 | paradigms | `asymptotic_notation` -> `complexity_classes` | necessary | Polynomial versus exponential growth. |
| 111 | paradigms | `backtracking` -> `complexity_classes` | necessary | The exact search NP problems fall back to. |
