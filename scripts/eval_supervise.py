"""Restart the queue driver when a run stalls (a hung local-model call or a sleeping laptop).

    uv run --project apps/api python scripts/eval_supervise.py --stage 2 --budget-hours 4

The driver is resumable, so killing and restarting it loses at most the item in flight. It is
restarted when no file under evaluation/reports/*/raw/ has changed for --stall-minutes. Each
restart is printed; the evaluated code path is not touched.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def newest_mtime() -> float:
    files = list((REPO / "evaluation" / "reports").glob("*/raw/*.jsonl"))
    return max((f.stat().st_mtime for f in files), default=0.0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage")
    ap.add_argument("--script", help="run this script instead of the stage queue (e.g. scripts/groq_batch.py)")
    ap.add_argument("--budget-hours", default="5")
    ap.add_argument("--stall-minutes", type=float, default=15)
    args = ap.parse_args()
    if args.script:
        cmd = ["uv", "run", "--project", "apps/api", "--group", "eval", "python", args.script]
    else:
        cmd = [
            "uv", "run", "--project", "apps/api", "python", "scripts/eval_queue.py",
            "--stage", args.stage, "--budget-hours", args.budget_hours,
        ]  # fmt: skip
    restarts = 0
    while True:
        proc = subprocess.Popen(cmd, cwd=REPO)
        started = time.time()
        while proc.poll() is None:
            time.sleep(30)
            idle = time.time() - max(newest_mtime(), started)
            if idle > args.stall_minutes * 60:
                restarts += 1
                print(f"[supervise] stalled {idle / 60:.0f} min; restart #{restarts}", flush=True)
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], check=False)
                break
        else:
            print(f"[supervise] driver exited with {proc.returncode}", flush=True)
            return int(proc.returncode or 0)


if __name__ == "__main__":
    sys.exit(main())
