"""Token estimation for budgeting, calibrated per provider + model from real, logged calls.

The context budget (app/tutor/gather.py) must be decided before any model is called, so it needs
an estimate. The default is the old rule of thumb, 4 characters per token (DEC-035). A calibrated
estimator replaces 4 with a chars-per-token ratio fitted on the provider's own reported counts.

How it is fitted (scripts/fit_token_estimator.py, documented in docs/ARCHITECTURE.md):
- Samples are real calls from token-profile runs: (prompt characters sent, messages sent, prompt
  tokens the provider reported). Only calls with `usage_reported` count; fake-provider calls never.
- Model: reported_tokens ≈ a · chars + b · messages (least squares, no intercept). `a` is tokens
  per character (chars_per_token = 1 / a); `b` is the chat-template overhead per message.
- Only the prompt side is fitted: that is what the budget limits. Output counts of reasoning models
  include hidden reasoning that has no visible characters, so an output ratio would be meaningless.
- The fit reports the mean absolute percentage error (MAPE) of the old 4-chars rule and of the
  fitted rule on the same samples, so the gain is visible, not assumed.
The fitted values live in token_calibration.json next to this file, keyed "provider:model".
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

CALIBRATION_FILE = Path(__file__).with_name("token_calibration.json")
DEFAULT_CHARS_PER_TOKEN = 4.0


@dataclass(frozen=True)
class Calibration:
    chars_per_token: float = DEFAULT_CHARS_PER_TOKEN
    tokens_per_message: float = 0.0
    n: int = 0  # samples the fit used
    mape_chars4: float | None = None  # error of the 4-chars rule on those samples
    mape_fitted: float | None = None  # error of this fit on the same samples
    fitted_on: str = ""  # run ids the samples came from


@dataclass(frozen=True)
class Sample:
    chars: int
    messages: int
    tokens: int  # provider-reported prompt tokens


def chars4(chars: int) -> int:
    return max(1, math.ceil(chars / DEFAULT_CHARS_PER_TOKEN)) if chars else 0


def _mape(pairs: Sequence[tuple[float, float]]) -> float:
    return sum(abs(p - t) / t for p, t in pairs) / len(pairs)


def fit(samples: Sequence[Sample], fitted_on: str = "") -> Calibration:
    """Least squares tokens = a·chars + b·messages (2x2 normal equations, no intercept)."""
    rows = [s for s in samples if s.tokens > 0 and s.chars > 0]
    if len(rows) < 2:
        raise ValueError("need at least 2 samples with reported tokens to fit")
    scc = sum(s.chars * s.chars for s in rows)
    scm = sum(s.chars * s.messages for s in rows)
    smm = sum(s.messages * s.messages for s in rows)
    sct = sum(s.chars * s.tokens for s in rows)
    smt = sum(s.messages * s.tokens for s in rows)
    det = scc * smm - scm * scm
    if det == 0 or smm == 0:
        a, b = sct / scc, 0.0
    else:
        a = (sct * smm - smt * scm) / det
        b = (scc * smt - scm * sct) / det
    if a <= 0:
        raise ValueError("fit produced a non-positive tokens-per-character ratio")
    if b < 0:  # overhead cannot be negative: refit the ratio alone
        a, b = sct / scc, 0.0
    fitted = [(a * s.chars + b * s.messages, float(s.tokens)) for s in rows]
    plain = [(float(chars4(s.chars)), float(s.tokens)) for s in rows]
    return Calibration(
        chars_per_token=round(1.0 / a, 4),
        tokens_per_message=round(b, 3),
        n=len(rows),
        mape_chars4=round(_mape(plain), 4),
        mape_fitted=round(_mape(fitted), 4),
        fitted_on=fitted_on,
    )


class TokenEstimator:
    """Estimates prompt tokens for one provider + model (4 chars per token when uncalibrated)."""

    def __init__(self, calibration: Calibration | None = None, key: str = "") -> None:
        self.calibration = calibration or Calibration()
        self.key = key

    @property
    def chars_per_token(self) -> float:
        return self.calibration.chars_per_token

    @property
    def calibrated(self) -> bool:
        return self.calibration.n > 0

    def tokens(self, text: str) -> int:
        """Tokens of one piece of text (no per-message overhead: used for context chunks)."""
        if not text:
            return 0
        return max(1, math.ceil(len(text) / self.chars_per_token))

    def chars_for(self, tokens: int) -> int:
        return int(tokens * self.chars_per_token)


def load_calibrations(path: Path = CALIBRATION_FILE) -> dict[str, Calibration]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {key: Calibration(**value) for key, value in (data.get("models") or {}).items()}


def save_calibrations(table: dict[str, Calibration], path: Path = CALIBRATION_FILE) -> None:
    body = {
        "about": "Prompt chars-per-token fitted on provider-reported counts; see app/llm/tokens.py",
        "models": {k: asdict(v) for k, v in sorted(table.items())},
    }
    path.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")


@lru_cache(maxsize=4)
def _cached_calibrations(path: Path, mtime: float) -> dict[str, Calibration]:
    return load_calibrations(path)


def estimator_for(provider: str, model: str, mode: str = "chars4") -> TokenEstimator:
    """`mode` "chars4" (the default rule) or "calibrated" (the fitted ratio for this model, or the
    default rule when the model was never calibrated)."""
    key = f"{provider}:{model}"
    if mode != "calibrated":
        return TokenEstimator(key=key)
    mtime = CALIBRATION_FILE.stat().st_mtime if CALIBRATION_FILE.exists() else 0.0
    return TokenEstimator(_cached_calibrations(CALIBRATION_FILE, mtime).get(key), key=key)
