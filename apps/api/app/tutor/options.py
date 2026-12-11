"""Token-saving options of the tutor pipeline (Finish Mode F2).

Every optimisation sits behind its own flag so the evaluation can measure the system with each one
on and off (docs/FINISH_PLAN.md F2/F5). Values come from Settings (env: OPT_*, TOKEN_ESTIMATOR);
evaluation scripts override them per run. The measured effect of each flag, and whether it was
accepted, is in evaluation/reports/*-token-optimisation/summary.md.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields, replace
from typing import Any

from app.core.config import Settings


@dataclass(frozen=True)
class TutorOptions:
    # How the context budget counts tokens: "chars4" (4 chars per token, DEC-035) or "calibrated"
    # (chars-per-token fitted on the active model's reported counts, app/llm/tokens.py).
    token_estimator: str = "chars4"

    @classmethod
    def from_settings(cls, settings: Settings) -> TutorOptions:
        return cls(token_estimator=settings.token_estimator)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def with_(self, **changes: Any) -> TutorOptions:
        return replace(self, **changes)

    @classmethod
    def flag_names(cls) -> list[str]:
        return [f.name for f in fields(cls) if f.type in ("bool", bool)]
