"""Run an ordered queue of evaluation configs with a wall-clock budget; safe to start again.

    uv run --project apps/api python scripts/eval_queue.py --stage 1
    uv run --project apps/api python scripts/eval_queue.py --stage 2 --budget-hours 5
    uv run --project apps/api python scripts/eval_queue.py --stage 3 --budget-hours 3   # judging
    uv run --project apps/api python scripts/eval_queue.py --stage 2 --status            # progress
    uv run --project apps/api python scripts/eval_queue.py --stage 4                     # Groq batch, one pass a day

The queue (order = priority; the lowest priorities are dropped first when the budget ends) is in
evaluation/configs/queue.json, committed before any run. The driver writes the declared scope
(configs, estimates, budget, deadline) to evaluation/reports/<date>-stage<N>-scope.json before it
starts and the outcome of every config at the end. Re-running it is the resume command: finished
configs are skipped and a half-finished one continues from its last saved item, so nothing that
finished is repeated. Items or configs the budget did not reach are listed as "not run, time
budget" and never appear in a results table.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REPORTS = REPO / "evaluation" / "reports"
CONFIGS = REPO / "evaluation" / "configs"
CLEAR = chr(27) + "[2J" + chr(27) + "[H"
QUEUE = CONFIGS / "queue.json"


def manifest_of(run_id: str) -> dict | None:
    p = REPORTS / run_id / "manifest.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def count_done(run_id: str) -> tuple[int, int | None]:
    items = REPORTS / run_id / "raw" / "items.jsonl"
    judged = REPORTS / run_id / "raw" / "judge.jsonl"
    p = judged if judged.exists() else items
    ok = set()
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if not r.get("error"):
                ok.add((r.get("item_id"), r.get("run")))
    m = manifest_of(run_id)
    return len(ok), (m or {}).get("items_planned") or (m or {}).get("items_available")


def show_status(names: list[str]) -> None:
    """One line per config (no tokens spent); spend and cap for configs that have a cost_cap."""
    cap_line = ""
    for name in names:
        text = (CONFIGS / f"{name}.yaml").read_text(encoding="utf-8")
        run_id = next(
            (ln.split(":", 1)[1].strip() for ln in text.splitlines() if ln.startswith("run_id:")), name
        )
        m = manifest_of(run_id)
        n, total = count_done(run_id)
        state = (m or {}).get("status", "not started" if not m else "running/stopped")
        print(f"{name:12s} {run_id:30s} {state:34s} {n}/{total}")
        if "cost_cap:" in text and not cap_line:
            import yaml

            sys.path.insert(0, str(REPO))
            from evaluation import cost_cap

            cap = yaml.safe_load(text)["cost_cap"]
            c = cost_cap.status(REPORTS, cap)
            cap_line = (
                f"\nspend so far: Rs {c['inr']:.2f} of Rs {c['cap_inr']} cap "
                f"(${c['usd']:.3f}; {c['tokens_in']} in / {c['tokens_out']} out tokens incl. thinking)"
            )
    print(cap_line)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stage", type=int, required=True, choices=(1, 2, 3, 4, 5, 6, 7))
    ap.add_argument("--budget-hours", type=float, default=None)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--watch", action="store_true", help="with --status: refresh every 30 s until Ctrl+C")
    args = ap.parse_args()
    q = json.loads(QUEUE.read_text(encoding="utf-8"))
    stage = q["stages"][str(args.stage)]
    hours = args.budget_hours if args.budget_hours is not None else stage["budget_hours"]
    names: list[str] = stage["configs"]

    if args.status:
        if not args.watch:
            show_status(names)
            return 0
        import time

        while True:
            print(CLEAR, end="")  # clear the screen
            print(f"stage {args.stage} status, {dt.datetime.now():%H:%M:%S} (Ctrl+C to leave)")
            show_status(names)
            time.sleep(30)

    start = dt.datetime.now(dt.UTC)
    deadline = start + dt.timedelta(hours=hours)
    scope_path = REPORTS / f"{q['date']}-stage{args.stage}-scope.json"
    scope = json.loads(scope_path.read_text(encoding="utf-8")) if scope_path.exists() else {
        "stage": args.stage, "declared": start.isoformat(timespec="seconds"),
        "budget_hours": hours, "queue_file": "evaluation/configs/queue.json",
        "planned_configs": names, "estimates_min": stage.get("estimates_min", {}),
        "sessions": [], "outcome": {},
    }  # fmt: skip
    scope["sessions"].append({"start": start.isoformat(timespec="seconds"),
                              "deadline": deadline.isoformat(timespec="seconds")})  # fmt: skip
    scope_path.write_text(json.dumps(scope, indent=2) + "\n", encoding="utf-8")
    print(f"stage {args.stage}: {len(names)} configs, budget {hours} h, deadline {deadline.isoformat(timespec='minutes')}", flush=True)

    # Wall-clock budget counts every session of the stage: earlier sessions' time is subtracted.
    spent = sum(
        (dt.datetime.fromisoformat(s["end"]) - dt.datetime.fromisoformat(s["start"])).total_seconds()
        for s in scope["sessions"][:-1] if "end" in s
    )  # fmt: skip
    deadline -= dt.timedelta(seconds=spent)
    for name in names:
        cfg = CONFIGS / f"{name}.yaml"
        is_judge = any(ln.startswith("judge:") for ln in cfg.read_text(encoding="utf-8").splitlines())
        script = "scripts/eval_judge.py" if args.stage == 3 or is_judge else "scripts/eval_run.py"
        run_id = next(ln.split(":", 1)[1].strip() for ln in cfg.read_text(encoding="utf-8").splitlines() if ln.startswith("run_id:"))
        m = manifest_of(run_id)
        if m and (m.get("status") == "complete" or (m.get("finished") and m.get("kind") in ("injection", "ragas_judge") and not m.get("errors") and m.get("items_not_run_time_budget", 0) == 0)):
            print(f"[skip] {name}: already complete", flush=True)
            scope["outcome"][name] = "complete"
            continue
        if dt.datetime.now(dt.UTC) >= deadline:
            print(f"[budget] {name}: not run, time budget", flush=True)
            scope["outcome"][name] = "not run, time budget"
            continue
        cmd = ["uv", "run", "--project", "apps/api", "--group", "eval", "python", script,
               "--config", str(cfg), "--deadline", deadline.isoformat()]  # fmt: skip
        if m:
            cmd.append("--resume")
        print(f"[run ] {name} ({'resume' if m else 'start'}) ...", flush=True)
        rc = subprocess.call(cmd, cwd=REPO)
        m = manifest_of(run_id)
        status = (m or {}).get("status") or ("stopped" if rc else "finished")
        scope["outcome"][name] = f"{status} (exit {rc})"
        scope_path.write_text(json.dumps(scope, indent=2) + "\n", encoding="utf-8")
    scope["sessions"][-1]["end"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    scope_path.write_text(json.dumps(scope, indent=2) + "\n", encoding="utf-8")
    print("queue pass finished:", json.dumps(scope["outcome"], indent=1), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
