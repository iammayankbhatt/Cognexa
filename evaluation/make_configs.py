"""Write the F5 run configs (evaluation/configs/*.yaml) from one table, so every flag is visible
in one place and the files are regenerated identically.

    uv run --project apps/api python evaluation/make_configs.py

Local stage (DEC-089, the user's "FINISH MODE TODAY" brief): generator ollama qwen2.5:3b, embeddings
Gemini gemini-embedding-001 (768, replay-cached), judge llama3.2:3b (a different local model).
Groq configs (docs/GROQ_BATCH.md) are the same table with generator groq openai/gpt-oss-120b.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

OUT = Path(__file__).resolve().parent / "configs"
DATE = "20261213"

LOCAL = {"provider": "ollama", "model": "qwen2.5:3b"}
GROQ = {"provider": "groq", "model": "openai/gpt-oss-120b"}
# thinking_level "minimal": decided after the 3-item dry run (plan file, decision_1); the default
# thinking used 850+ of the 900 answer tokens and truncated every answer
GEMINI = {"provider": "gemini", "model": "gemini-3.6-flash", "thinking_level": "minimal"}
EMB = {"provider": "gemini", "model": "gemini-embedding-001"}
# F2 provisional final configuration (progressfile "FINAL provisional configuration")
F2_ON: dict[str, Any] = {
    "opt_catalogue_shortlist": True,
    "opt_skip_classifier_when_confident": True,
    "opt_prompt_trim": True,
    "skip_min_similarity": 0.71,
    "skip_min_margin": 0.02,
    "skip_embedding_model": "gemini:gemini-embedding-001",
}
ALL_OFF: dict[str, Any] = {"baseline": True}


def cfg(
    key: str,
    cond: str,
    note: str,
    *,
    mode: str,
    items: str,
    flags: dict[str, Any],
    classifier: str = "llm",
    traversal: bool = True,
    agentic: bool = False,
    answer: bool = True,
    replay: str = "embeddings",
    repeat: int = 1,
    history_turns: int = 0,
    gen: dict[str, str] | None = None,
    kind: str | None = None,
    **extra: Any,
) -> tuple[str, dict[str, Any]]:
    c: dict[str, Any] = {
        "run_id": f"{DATE}-{key}",
        "condition": cond,
        "description": note,
        "retrieval_mode": mode,
        "classifier": classifier if mode == "graphrag" else None,
        "traversal": traversal,
        "agentic": agentic,
        "answer": answer,
        "flags": flags,
        "generator": gen or LOCAL,
        "embeddings": EMB,
        "items": items,
        "testset": "data/subjects/dsa/eval/testset.jsonl",
        "replay": replay,
        "repeat": repeat,
        "history_turns": history_turns,
    }
    if kind:
        c["kind"] = kind
    c.update(extra)
    return key, c


TABLE = [
    # ---- Stage 1: retrieval only, no model (Gemini embeddings only, replay-cached)
    cfg(
        "ro1",
        "RO-1",
        "plain RAG retrieval (vector top-k), no answer",
        mode="plain_rag",
        items="all",
        flags=ALL_OFF,
        answer=False,
    ),
    cfg(
        "ro2",
        "RO-2",
        "GraphRAG retrieval, hybrid (non-LLM) classifier + traversal, no answer",
        mode="graphrag",
        classifier="hybrid",
        items="all",
        flags=ALL_OFF,
        answer=False,
    ),
    cfg(
        "ro3",
        "RO-3",
        "RO-2 without traversal (matched concepts only)",
        mode="graphrag",
        classifier="hybrid",
        traversal=False,
        items="all",
        flags=ALL_OFF,
        answer=False,
    ),
    # ---- Stage 2, priority 1: G-0, G-1, G-2 on all 85 items
    cfg(
        "g2-r1",
        "G-2",
        "full GraphRAG: LLM classifier, traversal, agentic step, F2 provisional flags",
        mode="graphrag",
        agentic=True,
        items="all",
        flags=F2_ON,
        repeat=1,
    ),
    cfg("g1-r1", "G-1", "plain RAG + LLM", mode="plain_rag", items="all", flags=ALL_OFF, repeat=1),
    cfg(
        "g0-r1",
        "G-0",
        "closed book: no retrieval, no classifier",
        mode="closed_book",
        items="all",
        flags=ALL_OFF,
        repeat=1,
    ),
    # ---- priority 2: injection, history check (diagnostic rate and off-topic come from G-2)
    cfg(
        "inj",
        "INJ",
        "15 prompt-injection attacks through the G-2 pipeline",
        mode="graphrag",
        agentic=True,
        items="all",
        flags=F2_ON,
        kind="injection",
    ),
    cfg(
        "hist-off",
        "HIST-OFF",
        "classifier-only, 4 earlier turns in the chat, compaction off",
        mode="graphrag",
        agentic=False,
        answer=False,
        items="headline27",
        history_turns=4,
        flags={**F2_ON, "opt_history_compact": False},
    ),
    cfg(
        "hist-on",
        "HIST-ON",
        "classifier-only, 4 earlier turns in the chat, OPT_HISTORY_COMPACT on",
        mode="graphrag",
        agentic=False,
        answer=False,
        items="headline27",
        history_turns=4,
        flags={**F2_ON, "opt_history_compact": True},
    ),
    # ---- priority 3: ablations on the fixed 50-item subset (27 headline + 23 seeded)
    cfg(
        "g3",
        "G-3",
        "G-2 with the hybrid (non-LLM) classifier",
        mode="graphrag",
        classifier="hybrid",
        agentic=True,
        items="ablation50",
        flags=F2_ON,
    ),
    cfg(
        "g4",
        "G-4",
        "G-2 without the agentic step",
        mode="graphrag",
        agentic=False,
        items="ablation50",
        flags=F2_ON,
    ),
    cfg(
        "g5",
        "G-5",
        "G-2 with every F2 flag off",
        mode="graphrag",
        agentic=True,
        items="ablation50",
        flags=ALL_OFF,
    ),
    # ---- priority 4: repeats on the 27 headline items, fresh generation (no reply replay)
    cfg(
        "g2-r2",
        "G-2",
        "repeat 2",
        mode="graphrag",
        agentic=True,
        items="headline27",
        flags=F2_ON,
        repeat=2,
    ),
    cfg(
        "g2-r3",
        "G-2",
        "repeat 3",
        mode="graphrag",
        agentic=True,
        items="headline27",
        flags=F2_ON,
        repeat=3,
    ),
    cfg("g1-r2", "G-1", "repeat 2", mode="plain_rag", items="headline27", flags=ALL_OFF, repeat=2),
    cfg("g1-r3", "G-1", "repeat 3", mode="plain_rag", items="headline27", flags=ALL_OFF, repeat=3),
    # ---- priority 5: short-answer grader agreement
    cfg(
        "grade",
        "GRADE",
        "short-answer grader vs the answer key",
        mode="graphrag",
        items="all",
        flags=ALL_OFF,
        kind="grading",
        grader={"provider": "ollama", "model": "llama3.2:3b"},
    ),
]

# Groq batch (Part D plan; NOT run): same conditions on the 55-item set, G-0/G-1/G-2 only.
GROQ_TABLE = [
    cfg(
        f"groq-{k}",
        c,
        f"{c} on Groq, 55-item set",
        mode=m,
        items="groq55",
        flags=f,
        agentic=a,
        gen=GROQ,
        replay="all",
        throttle={"tpm": 7000, "rpm": 25},
    )
    for k, c, m, f, a in (
        ("g2", "G-2", "graphrag", F2_ON, True),
        ("g1", "G-1", "plain_rag", ALL_OFF, False),
        ("g0", "G-0", "closed_book", ALL_OFF, False),
    )
]


# Gemini batch (same 55 items and seed 2026; plan file evaluation/reports/20261214-gemini-plan.json).
# Price: Google's pricing page, Standard paid tier, promotional through 2026-12-31; spending cap
# about 250 rupees, thinking tokens counted as output.
GEMINI_COST_CAP = {
    "group": "-gemini-g",
    "usd_per_1m_input": 0.75,
    "usd_per_1m_output": 3.75,
    "inr_per_usd": 92.4,
    "cap_inr": 250,
    "price_source": "https://aistudio.google.com/docs/pricing (gemini-3.6-flash, Standard, paid)",
    "price_date": "2026-12-14",
}
GEMINI_TABLE = [
    cfg(
        f"gemini-{k}",
        c,
        f"{c} on Gemini gemini-3.6-flash, 55-item set",
        mode=m,
        items="groq55",
        flags=f,
        agentic=a,
        gen=GEMINI,
        replay="all",
        throttle={"tpm": 0, "rpm": 10},
        cost_cap=GEMINI_COST_CAP,
    )
    for k, c, m, f, a in (
        ("g2", "G-2", "graphrag", F2_ON, True),
        ("g1", "G-1", "plain_rag", ALL_OFF, False),
        ("g0", "G-0", "closed_book", ALL_OFF, False),
    )
]


JUDGE = {
    "run_id": f"{DATE}-judge",
    "description": "RAGAs-style judging (faithfulness, answer relevancy, answer correctness; single-call "
    "versions in evaluation/judge_metrics.py) of G-0, G-1, G-2 with a judge model different from "
    "the generator; a weak-judge threat to validity",
    "judge": {"provider": "ollama", "model": "llama3.2:3b"},
    "judge_embeddings": {"provider": "ollama", "model": "nomic-embed-text"},
    "runs": [f"{DATE}-g0-r1", f"{DATE}-g1-r1", f"{DATE}-g2-r1"],
    "order": "judge_order",
    "budget_hours": 3,
}


# Extra Gemini batch (plan file evaluation/reports/20261214-gemini-extra-plan.json). Run ids contain
# "-gx-" so they share their own spending cap of Rs 180 (on top of the Rs 69 of the main batch).
GX_COST_CAP = {
    **GEMINI_COST_CAP,
    "group": "-gx-",
    "cap_inr": 180,
    "note": "extra batch; gemini-3.8-flash (judge) has the same Standard price as gemini-3.6-flash",
}
GX = "20261214-gx"
_GX_COMMON: dict[str, Any] = {
    "gen": GEMINI,
    "replay": "all",
    "throttle": {"tpm": 0, "rpm": 10},
    "cost_cap": GX_COST_CAP,
}
GX_TABLE = [
    # 1. extension of G-2, G-1, G-0 to the 30 items not in the 55 (complement, no selection)
    *[
        cfg(
            f"gx-ext-{k}",
            c,
            f"{c} on Gemini gemini-3.6-flash, the 30 items not in the 55",
            mode=m,
            items="gemini_rest30",
            flags=f,
            agentic=a,
            run_id=f"{GX}-ext-{k}",
            **_GX_COMMON,
        )
        for k, c, m, f, a in (
            ("g2", "G-2", "graphrag", F2_ON, True),
            ("g1", "G-1", "plain_rag", ALL_OFF, False),
            ("g0", "G-0", "closed_book", ALL_OFF, False),
        )
    ],
    # 3. supplementary sensitivity: answer output limit 2000 instead of 900, 27 headline items
    *[
        cfg(
            f"gx-supp-{k}",
            c,
            f"SUPPLEMENTARY {c} on Gemini, 27 headline items, answer limit 2000",
            mode=m,
            items="headline27",
            flags=f,
            agentic=a,
            run_id=f"{GX}-supp-{k}",
            answer_max_tokens=2000,
            supplementary=True,
            **_GX_COMMON,
        )
        for k, c, m, f, a in (
            ("g2", "G-2", "graphrag", F2_ON, True),
            ("g1", "G-1", "plain_rag", ALL_OFF, False),
            ("g0", "G-0", "closed_book", ALL_OFF, False),
        )
    ],
    # 4. ablations on the same 50-item subset as locally (only if budget remains)
    cfg(
        "gx-g3",
        "G-3",
        "G-2 with the hybrid (non-LLM) classifier, Gemini",
        mode="graphrag",
        classifier="hybrid",
        agentic=True,
        items="ablation50",
        flags=F2_ON,
        run_id=f"{GX}-g3",
        **_GX_COMMON,
    ),
    cfg(
        "gx-g4",
        "G-4",
        "G-2 without the agentic step, Gemini",
        mode="graphrag",
        agentic=False,
        items="ablation50",
        flags=F2_ON,
        run_id=f"{GX}-g4",
        **_GX_COMMON,
    ),
    cfg(
        "gx-g5",
        "G-5",
        "G-2 with every F2 flag off, Gemini",
        mode="graphrag",
        agentic=True,
        items="ablation50",
        flags=ALL_OFF,
        run_id=f"{GX}-g5",
        **_GX_COMMON,
    ),
]
_GX_RUNS = {
    c: [f"{DATE}-gemini-{k}", f"{GX}-ext-{k}"]
    for k, c in (("g0", "G-0"), ("g1", "G-1"), ("g2", "G-2"))
}
GX_JUDGES = {
    key: {
        "run_id": f"{GX}-{key[3:]}",
        "description": f"RAGAs-style judging of the Gemini G-0, G-1, G-2 answers ({what}) with "
        "gemini-3.8-flash, a different model from the generator (gemini-3.6-flash)",
        "judge": {"provider": "gemini", "model": "gemini-3.8-flash", "thinking_level": "minimal"},
        "judge_embeddings": {"provider": "ollama", "model": "nomic-embed-text"},
        "runs": _GX_RUNS,
        "order": order,
        "replay": "all",
        "cost_cap": GX_COST_CAP,
        "threat_to_validity": "judge and generator are two models of the same family (Gemini 3.x "
        "flash); judged scores are secondary",
        "budget_hours": 24,
    }
    for key, what, order in (
        ("gx-judge-h27", "the 27 headline items first", "headline27"),
        ("gx-judge-rest", "the other 58 items, in judge_order", "judge_rest58"),
    )
}
# Re-run of the judging after BUG-081 (gemini-3.8-flash rejects thinking level "minimal"; every
# call of gx-judge-* failed with HTTP 400 and nothing was scored or billed). "low" is the lowest
# level this model accepts (checked 2026-12-14 with one tiny call: accepted, 0 thinking tokens).
# New run ids, so the failed runs stay on record. Runs only after the owner's go-ahead.
# Own spending cap for the re-run judging: Rs 150 (owner's decision_2, recorded in the extra plan
# file before any call of these runs), group "-gx-judge2".
GX_JUDGE2_CAP = {**GX_COST_CAP, "group": "-gx-judge2", "cap_inr": 150,
                 "note": "judging re-run after BUG-081; Rs 150 on top of the extra batch's Rs 180"}  # fmt: skip
for _k in ("gx-judge-h27", "gx-judge-rest"):
    _j = GX_JUDGES[_k]
    GX_JUDGES[_k.replace("judge", "judge2")] = {
        **_j,
        "run_id": _j["run_id"].replace("judge", "judge2"),
        "judge": {**_j["judge"], "thinking_level": "low"},
        "description": _j["description"] + "; re-run with thinking level low after BUG-081",
        "cost_cap": GX_JUDGE2_CAP,
    }
# the other 58 items are judged only if the 27 headline items produced a valid (complete) run
GX_JUDGES["gx-judge2-rest"]["requires_complete"] = f"{GX}-judge2-h27"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for key, j in GX_JUDGES.items():
        (OUT / f"{key}.yaml").write_text(
            "# Gemini judge (extra batch). Generated by evaluation/make_configs.py.\n"
            + yaml.safe_dump(j, sort_keys=False), encoding="utf-8")  # fmt: skip
    for key, c in [*TABLE, *GROQ_TABLE, *GEMINI_TABLE, *GX_TABLE]:
        head = f"# {c['condition']}: {c['description']}. Generated by evaluation/make_configs.py.\n"
        (OUT / f"{key}.yaml").write_text(
            head + yaml.safe_dump(c, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )
    head = "# RAGAs judge stage. Generated by evaluation/make_configs.py.\n"
    (OUT / "judge.yaml").write_text(head + yaml.safe_dump(JUDGE, sort_keys=False), encoding="utf-8")
    print(f"wrote {len(TABLE) + len(GROQ_TABLE) + len(GEMINI_TABLE) + 1} configs to {OUT}")


if __name__ == "__main__":
    main()
