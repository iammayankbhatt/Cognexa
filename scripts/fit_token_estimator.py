"""Fit the prompt chars-per-token ratio per provider + model from real, logged calls.

    uv run --project apps/api python scripts/fit_token_estimator.py <run-id> [<run-id> ...]
    uv run --project apps/api python scripts/fit_token_estimator.py <run-id> ... --write

Reads evaluation/reports/<run-id>/raw/calls.jsonl of token-profile runs, keeps calls whose usage
the provider reported (fake-provider calls never count), fits
    reported_prompt_tokens ≈ chars / chars_per_token + tokens_per_message · messages
per provider:model (app/llm/tokens.py explains the model), prints the fit with the error of the
old 4-chars rule beside it, and with --write stores it in app/llm/token_calibration.json, which
TOKEN_ESTIMATOR=calibrated uses for the context budget.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from app.llm.tokens import (  # noqa: E402
    CALIBRATION_FILE,
    Calibration,
    Sample,
    fit,
    load_calibrations,
    save_calibrations,
)

REPORTS = REPO / "evaluation" / "reports"


def samples_by_model(run_ids: list[str]) -> dict[str, list[Sample]]:
    out: dict[str, list[Sample]] = {}
    for run_id in run_ids:
        path = REPORTS / run_id / "raw" / "calls.jsonl"
        if not path.exists():
            raise SystemExit(f"no calls file for run {run_id}: {path}")
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            c = json.loads(line)
            if not c.get("usage_reported") or c.get("provider") == "fake":
                continue
            if int(c.get("attempts") or 1) > 1 and c.get("role") in ("classifier", "controller"):
                # a JSON repair adds a second prompt into the same record: not one call
                continue
            out.setdefault(f"{c['provider']}:{c['model']}", []).append(
                Sample(int(c["prompt_chars"]), int(c["prompt_messages"]), int(c["tokens_in"]))
            )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("run_ids", nargs="+")
    parser.add_argument("--write", action="store_true", help="update token_calibration.json")
    args = parser.parse_args()
    table: dict[str, Calibration] = load_calibrations()
    found = samples_by_model(args.run_ids)
    if not found:
        print("no calls with provider-reported usage in those runs")
        return 1
    for key, samples in sorted(found.items()):
        try:
            cal = fit(samples, fitted_on=",".join(args.run_ids))
        except ValueError as e:
            print(f"{key}: not fitted ({e})")
            continue
        print(
            f"{key}: n={cal.n}  chars/token={cal.chars_per_token}  "
            f"tokens/message={cal.tokens_per_message}  "
            f"MAPE 4-chars={cal.mape_chars4:.1%}  MAPE fitted={cal.mape_fitted:.1%}"
        )
        table[key] = cal
    if args.write:
        save_calibrations(table)
        print(f"wrote {CALIBRATION_FILE.relative_to(REPO / 'apps' / 'api')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
