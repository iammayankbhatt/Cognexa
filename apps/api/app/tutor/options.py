"""Token-saving options of the tutor pipeline (Finish Mode F2).

Every optimisation sits behind its own flag so the evaluation can measure the system with each one
on and off (docs/FINISH_PLAN.md F2/F5). Values come from Settings (env: OPT_*, TOKEN_ESTIMATOR and
the parameters below); evaluation scripts override them per run (scripts/token_profile.py --opt).
The measured effect of each flag, and whether it was accepted, is in
evaluation/reports/*-token-optimisation/summary.md.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, replace
from typing import Any

from app.core.config import Settings
from app.tutor.hybrid import SkipThresholds

DEFAULT_INTENT_BUDGETS: dict[str, int] = {
    "explain": 2000,
    "example": 2400,
    "complexity": 1600,
    "other": 2000,
    "debug": 3000,
    "compare": 3000,
}


@dataclass(frozen=True)
class TutorOptions:
    # How the context budget counts tokens: "chars4" (4 chars per token, DEC-035) or "calibrated"
    # (chars-per-token fitted on the active model's reported counts, app/llm/tokens.py).
    token_estimator: str = "chars4"
    # (a) Show the classifier only the top-K hybrid candidates instead of the whole catalogue.
    opt_catalogue_shortlist: bool = False
    shortlist_k: int = 12
    # (b) Skip the classifier call when full-text and embeddings agree decisively. Thresholds are
    # tuned per embedding model on the dev split; with no thresholds for the active model it never
    # skips.
    opt_skip_classifier_when_confident: bool = False
    skip_min_similarity: float = 1.0
    skip_min_margin: float = 1.0
    skip_embedding_model: str = ""
    # (c) Context budget by intent (the table), capped at CONTEXT_TOKEN_BUDGET.
    opt_intent_budget: bool = False
    intent_budgets: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_INTENT_BUDGETS))
    # (d) Keep the last `history_keep_turns` exchanges verbatim, summarise older ones.
    opt_history_compact: bool = False
    history_keep_turns: int = 2
    # (e) Shorter system prompts with the same rules (app/tutor/trimmed_prompts.py).
    opt_prompt_trim: bool = False
    # (f) Keep system prompts identical across turns (dynamic parts moved to the user message), so
    # a provider's automatic prefix cache can reuse them.
    opt_prompt_cache_order: bool = False
    # (g) Reasoning effort sent with the classifier and controller calls ("low" | "medium" |
    # "high", Groq gpt-oss only). Empty = not sent: the provider's default applies.
    opt_reasoning_effort: str = ""

    @property
    def reasoning_effort(self) -> str | None:
        return self.opt_reasoning_effort or None

    @classmethod
    def from_settings(cls, settings: Settings) -> TutorOptions:
        return cls(
            token_estimator=settings.token_estimator,
            opt_catalogue_shortlist=settings.opt_catalogue_shortlist,
            shortlist_k=settings.shortlist_k,
            opt_skip_classifier_when_confident=settings.opt_skip_classifier_when_confident,
            skip_min_similarity=settings.skip_classifier_min_similarity,
            skip_min_margin=settings.skip_classifier_min_margin,
            skip_embedding_model=settings.skip_classifier_embedding_model or "",
            opt_intent_budget=settings.opt_intent_budget,
            intent_budgets={**DEFAULT_INTENT_BUDGETS, **settings.intent_budgets},
            opt_history_compact=settings.opt_history_compact,
            history_keep_turns=settings.history_keep_turns,
            opt_prompt_trim=settings.opt_prompt_trim,
            opt_prompt_cache_order=settings.opt_prompt_cache_order,
            opt_reasoning_effort=settings.opt_reasoning_effort,
        )

    @property
    def skip_thresholds(self) -> SkipThresholds | None:
        if not self.opt_skip_classifier_when_confident or not self.skip_embedding_model:
            return None
        return SkipThresholds(
            self.skip_min_similarity, self.skip_min_margin, self.skip_embedding_model
        )

    def budget_for(self, intent: str, cap: int) -> int:
        """The context budget for a question's intent (the cap when the option is off)."""
        if not self.opt_intent_budget:
            return cap
        return min(cap, int(self.intent_budgets.get(intent, cap)))

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def with_(self, **changes: Any) -> TutorOptions:
        return replace(self, **changes)

    @classmethod
    def flag_names(cls) -> list[str]:
        return [f.name for f in fields(cls) if f.name.startswith("opt_")]
