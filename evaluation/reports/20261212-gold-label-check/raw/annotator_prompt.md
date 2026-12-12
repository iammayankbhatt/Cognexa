# Task given to the annotator sub-agent

Agent tool call: description='Independent gold-label annotation', subagent_type='general-purpose', model='opus'

---

You are an independent annotator for a Data Structures & Algorithms tutoring test set. Work ONLY from the input file below. Do not open, search or read any other file: not the repository, not any YAML, JSONL or Markdown in it, and nothing under data/, docs/, evaluation/ or apps/. This is a blind consistency check, so it must not be influenced by existing labels or graph data.

Input (read this one file): C:/Users/ASPIRE~1/AppData/Local/Temp/claude/s/424571704426/scratchpad/gold/gold_input.md
It lists 69 concepts (id: one-line description) and 85 student questions (id: text).

For EVERY question, decide:
- gold_concepts: the concept id(s) from the list that the question is about, meaning the concept(s) a correct and complete answer must explain. Usually one. List two or three only if the question explicitly involves several (for example a comparison). Use [] if the question is not about any concept in the list (for example it is not about computing or DSA at all).
- gold_prerequisites: at most one concept id that is NOT named or clearly referred to in the question, but that the student must understand to resolve their problem. This is the hidden, more basic concept that explains the symptom they describe. Use [] when no such hidden prerequisite is needed, for example when the question directly asks about a concept, or the misunderstanding is about the concept itself.
- reason: one short line explaining your choice.

Use only concept ids that appear in the list, exactly as written. Judge each question on its own text.

Write the result as JSON Lines, one object per question in the input order, to:
C:/Users/ASPIRE~1/AppData/Local/Temp/claude/s/424571704426/scratchpad/gold/annotator.jsonl
Each line: {"id": "ts-001", "gold_concepts": [...], "gold_prerequisites": [...], "reason": "..."}

Use the Write tool for the output file. Check that it has exactly 85 lines and that every id from the input appears once. Your final reply: the number of lines written, how many items have a non-empty gold_prerequisites, and how many have empty gold_concepts. Nothing else.
