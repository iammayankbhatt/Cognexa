"""Spending cap for paid-provider evaluation runs (harness only).

Spend is estimated from the provider-reported tokens in `raw/calls.jsonl` of every run whose run id
contains `cap_group` (all runs of one batch share one cap). Calls reused from the replay cache cost
nothing and are not counted. `tokens_out` already includes thinking tokens (they are billed as
output). Cached input is priced as ordinary input, so the estimate errs high. Embedding calls
(replay-cached, tiny) and refused calls that report no tokens are not counted; the manifest says so.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def spent_usd(
    reports: Path, group: str, usd_in_1m: float, usd_out_1m: float
) -> tuple[float, int, int]:
    """(estimated dollars, real input tokens, real output tokens) over all runs of the group."""
    tin = tout = 0
    for p in reports.glob(f"*{group}*/raw/calls.jsonl"):
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            c = json.loads(line)
            if c.get("replayed"):
                continue
            tin += int(c.get("tokens_in") or 0)
            tout += int(c.get("tokens_out") or 0)
    return tin * usd_in_1m / 1e6 + tout * usd_out_1m / 1e6, tin, tout


def status(reports: Path, cap: dict[str, Any]) -> dict[str, Any]:
    usd, tin, tout = spent_usd(
        reports, cap["group"], cap["usd_per_1m_input"], cap["usd_per_1m_output"]
    )
    inr = usd * cap["inr_per_usd"]
    return {
        "usd": round(usd, 4), "inr": round(inr, 2), "tokens_in": tin, "tokens_out": tout,
        "cap_inr": cap["cap_inr"], "reached": inr >= cap["cap_inr"],
    }  # fmt: skip
