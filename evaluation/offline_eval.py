"""Offline evaluation of the F2 flags (no model calls): what each flag changes that needs no model.

Source: a finished token-profile run. Its real classifications (matched concepts in order, intent,
on-topic decision, final traversal depth, number of controller steps, quick-check exchange) are
HELD FIXED; everything downstream is recomputed with the real code under two option sets, the
baseline and the candidate, so the two are computed the same way:

- retrieval: traversal + gather under the context budget the options give (OPT_INTENT_BUDGET) ->
  context tokens, retrieved chunks, prerequisite hit rate;
- prompts: the exact messages each role would send (classifier, controller, answer) under the
  options (OPT_PROMPT_TRIM, OPT_PROMPT_CACHE_ORDER, OPT_CATALOGUE_SHORTLIST, OPT_HISTORY_COMPACT),
  as characters and as estimated tokens (a chars/token + per-message fit on the source run's own
  provider-reported counts; the error of the baseline estimate against those counts is reported);
- hybrid ranking (full text + embeddings, no LLM): shortlist recall, and which items
  OPT_SKIP_CLASSIFIER_WHEN_CONFIDENT would skip. A skipped item's concept and intent come from the
  ranking and the heuristic, exactly as classify() does, so the skip flag's concept accuracy and
  prerequisite hit rate are fully determined offline.

What this cannot measure: how a model's reply changes when its prompt changes (concept accuracy
under a new classifier prompt, controller decisions, answer length). Those need real calls.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.llm.embeddings import EmbeddingProvider
from app.llm.groq import schema_instruction
from app.llm.tokens import Calibration, Sample, fit
from app.llm.types import Message
from app.tutor.answer import answer_messages
from app.tutor.catalogue import Catalogue
from app.tutor.classify import (
    Classification,
    classifier_messages,
    heuristic_intent,
    shortlist_text,
)
from app.tutor.controller import ControllerDecision, controller_messages
from app.tutor.gather import gather
from app.tutor.history import compact_history
from app.tutor.hybrid import hybrid_rank, query_text
from app.tutor.options import TutorOptions
from app.tutor.trace import ConceptMatch, Intent
from app.tutor.traverse import traverse
from evaluation import metrics

ROLES = ("classifier", "controller", "answer")


def calibration_from(calls: Sequence[Mapping[str, Any]]) -> Calibration | None:
    """Fit on the source run's own provider-reported prompt counts (None if it has none)."""
    samples = [
        Sample(int(c["prompt_chars"]), int(c["prompt_messages"]), int(c["tokens_in"]))
        for c in calls
        if c.get("usage_reported") and c.get("prompt_chars") and not c.get("replayed")
    ]
    try:
        return fit(samples, fitted_on="source run")
    except ValueError:
        return None


def estimate(messages: Sequence[Message], cal: Calibration | None) -> int:
    chars = sum(len(m.content) for m in messages)
    if cal is None:
        return -(-chars // 4)
    return round(chars / cal.chars_per_token + cal.tokens_per_message * len(messages))


def _history(options: TutorOptions, history: Sequence[Message]) -> list[Message]:
    if options.opt_history_compact:
        return compact_history(history, keep=options.history_keep_turns)
    return list(history)


async def evaluate_item(
    record: Mapping[str, Any],
    *,
    graph: Any,
    catalogue: Catalogue,
    options: TutorOptions,
    context_budget: int,
    embedder: EmbeddingProvider | None,
    history: Sequence[Message] = (),
    cal: Calibration | None = None,
    schema_message: bool = False,
) -> dict[str, Any]:
    """One source item under `options`. Returns retrieval, prompt and ranking measures.
    `schema_message`: the provider adds a schema instruction to JSON calls (Groq), so count it."""
    question = str(record["question"])
    gold = list(record.get("gold_concepts") or [])
    hist = _history(options, history)
    out: dict[str, Any] = {
        "item_id": record["item_id"],
        "category": record.get("category"),
        "gold_concepts": gold,
        "gold_prerequisites": list(record.get("gold_prerequisites") or []),
    }

    # ---- hybrid ranking: shortlist and skip (no LLM)
    shortlist: list[str] | None = None
    skipped_to: str | None = None
    skip = options.skip_thresholds
    if options.opt_catalogue_shortlist or skip is not None:
        ranking = await hybrid_rank(
            query=query_text(question, hist),
            catalogue=catalogue,
            repo=graph,
            embedder=embedder,
            k=max(options.shortlist_k, 5),
        )
        if skip is not None and not hist and embedder is not None:
            skipped_to = skip.decisive(ranking, f"{embedder.name}:{embedder.model}")
        if options.opt_catalogue_shortlist and skipped_to is None:
            shortlist = ranking.shortlist(options.shortlist_k) or None
    out["shortlist"] = shortlist
    out["shortlist_has_gold"] = (
        any(g in shortlist for g in gold) if (shortlist is not None and gold) else None
    )
    out["classifier_skipped"] = skipped_to is not None

    # ---- the classification: held fixed from the source, unless the skip decides it
    if skipped_to is not None:
        matched_ids, intent, on_topic = [skipped_to], heuristic_intent(question), True
    else:
        matched_ids = [c for c in record.get("matched") or [] if c in catalogue.by_id]
        intent = record.get("intent") or "explain"
        on_topic = bool(record.get("is_on_topic"))
    out.update(matched=matched_ids, intent=intent, is_on_topic=on_topic)

    # ---- prompts and retrieval
    prompts: dict[str, list[list[Message]]] = {r: [] for r in ROLES}
    if skipped_to is None:
        prompts["classifier"].append(
            classifier_messages(
                catalogue,
                question,
                hist,
                catalogue_text=shortlist_text(catalogue, shortlist) if shortlist else None,
                trim=options.opt_prompt_trim,
                cache_order=options.opt_prompt_cache_order,
            )
        )
    contexts: list[dict[str, Any]] = []
    out["context_tokens"] = 0
    if on_topic and matched_ids:
        matched = [
            ConceptMatch(
                id=c, name=catalogue.name(c), confidence=1.0, reason="held fixed", source="llm"
            )
            for c in matched_ids
        ]
        trace = record.get("trace") or {}
        depth = int(trace.get("depth") or 2)
        concepts = await traverse(graph, matched, {}, depth=depth)
        budget = options.budget_for(_intent(intent), context_budget)
        gathered = await gather(graph, concepts, _intent(intent), budget)
        contexts = [{"id": c.id, "concept_id": c.concept_id, "tokens": c.tokens}
                    for c in gathered.chunks]  # fmt: skip
        out.update(context_tokens=gathered.used_tokens, budget_tokens=budget)
        # the controller still runs when the classifier is skipped: same steps as the source
        for step in range(1, len(record.get("controller") or []) + 1):
            prompts["controller"].append(
                controller_messages(
                    question=question,
                    intent=_intent(intent),
                    concepts=concepts,
                    context_tokens=gathered.used_tokens,
                    depth=depth,
                    step=step,
                    allow_diagnostic=True,
                    trim=options.opt_prompt_trim,
                )
            )
        if record.get("answered") or record.get("turns") == 2:
            asked = record.get("diagnostic")
            reply = record.get("quick_check_reply")
            prompts["answer"].append(
                answer_messages(
                    mode="graphrag",
                    question=question,
                    context=gathered.blocks,
                    concepts=concepts,
                    history=hist,
                    diagnostic=(str(asked), str(reply)) if (asked and reply) else None,
                    trim=options.opt_prompt_trim,
                    cache_order=options.opt_prompt_cache_order,
                )
            )
    out["contexts"] = contexts
    out["prerequisite_hit"] = metrics.prerequisite_hit(
        {"gold_prerequisites": out["gold_prerequisites"], "contexts": contexts}
    )
    out["concept_hit@1"] = metrics.concept_hit_at_k({"gold_concepts": gold,
                                                      "matched": matched_ids}, 1)  # fmt: skip
    if schema_message:
        schemas: dict[str, dict[str, Any]] = {
            "classifier": Classification.model_json_schema(),
            "controller": ControllerDecision.model_json_schema(),
        }
        for role, schema in schemas.items():
            note = Message("system", schema_instruction(schema))
            prompts[role] = [[note, *msgs] for msgs in prompts[role]]
    out["prompt_chars"] = {
        r: sum(sum(len(m.content) for m in msgs) for msgs in prompts[r]) for r in ROLES
    }
    out["prompt_tokens_est"] = {r: sum(estimate(msgs, cal) for msgs in prompts[r]) for r in ROLES}
    out["prompt_calls"] = {r: len(prompts[r]) for r in ROLES}
    return out


def _intent(value: str) -> Intent:
    return value  # type: ignore[return-value]


def summarise(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    def mean(vals: Sequence[float | None]) -> float | None:
        v = [x for x in vals if x is not None]
        return sum(v) / len(v) if v else None

    return {
        "items": len(rows),
        "concept_accuracy@1": mean([r["concept_hit@1"] for r in rows]),
        "prerequisite_hit_rate": mean([r["prerequisite_hit"] for r in rows]),
        "context_tokens_mean": mean([float(r["context_tokens"]) for r in rows]),
        "classifier_skipped": sum(1 for r in rows if r["classifier_skipped"]),
        "shortlist_recall": mean(
            [
                None if r["shortlist_has_gold"] is None else float(r["shortlist_has_gold"])
                for r in rows
            ]
        ),
        "prompt_tokens_est_mean": {
            role: mean([float(r["prompt_tokens_est"][role]) for r in rows]) for role in ROLES
        },
        "prompt_tokens_est_total_mean": mean(
            [float(sum(r["prompt_tokens_est"].values())) for r in rows]
        ),
    }


def estimate_error(
    rows: Sequence[Mapping[str, Any]], calls: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """Baseline-options offline estimate vs the source run's provider-reported prompt tokens, per
    role and item (only items whose source attempt has reported counts)."""
    actual: dict[tuple[str, str], int] = {}
    finals = {(str(r["item_id"])) for r in rows}
    last_attempt: dict[str, int] = {}
    for c in calls:
        last_attempt[str(c["item_id"])] = max(last_attempt.get(str(c["item_id"]), 0),
                                              int(c.get("attempt", 1)))  # fmt: skip
    for c in calls:
        iid = str(c["item_id"])
        if iid in finals and int(c.get("attempt", 1)) == last_attempt[iid] and \
                c.get("usage_reported"):  # fmt: skip
            actual[(iid, str(c["role"]))] = actual.get((iid, str(c["role"])), 0) + \
                int(c["tokens_in"])  # fmt: skip
    out: dict[str, Any] = {}
    for role in ROLES:
        pairs = [
            (float(r["prompt_tokens_est"][role]), float(actual[(str(r["item_id"]), role)]))
            for r in rows
            if (str(r["item_id"]), role) in actual and actual[(str(r["item_id"]), role)] > 0
        ]
        out[role] = {
            "n": len(pairs),
            "mape": (sum(abs(e - a) / a for e, a in pairs) / len(pairs)) if pairs else None,
        }
    return out
