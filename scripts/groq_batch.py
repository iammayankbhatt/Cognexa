"""Groq batch (docs/GROQ_BATCH.md option b): F2 final, then G-2, G-1, G-0 on 55 items, then the optional F2 baseline.

    uv run --project apps/api --group eval python scripts/groq_batch.py --preflight   # once, before any call
    uv run --project apps/api --group eval python scripts/groq_batch.py --status      # no tokens spent
    uv run --project apps/api --group eval python scripts/groq_batch.py               # run or resume

Harness only: it starts the existing scripts with fixed arguments and changes no pipeline, prompt,
config or flag. Order: F2 final (provisional flags, 30 items; its calls replay into G-2), queue stage 4 (G-2,
G-1, G-0), then the F2 baseline (flags off, 30 items), an optional confirmation. Finished items are skipped; a provider daily limit stops the
step cleanly (status "partial: provider daily limit") and the whole script, with no waiting or
retry loop (no --wait-daily). Run it once per day.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REPORTS = REPO / "evaluation" / "reports"
CONFIGS = REPO / "evaluation" / "configs"
DAY = "20261214"
PLAN = REPORTS / f"{DAY}-groq-plan.json"
PROVIDER = ["--provider", "groq", "--model", "openai/gpt-oss-120b", "--embedding-provider", "gemini",
            "--embedding-model", "gemini-embedding-001", "--tpm", "7000", "--rpm", "25"]  # fmt: skip
FINAL_OPTS = ["opt_catalogue_shortlist=true", "opt_prompt_trim=true",
              "opt_skip_classifier_when_confident=true", "skip_min_similarity=0.71",
              "skip_min_margin=0.02", "skip_embedding_model=gemini:gemini-embedding-001"]  # fmt: skip
F2_STEPS = {"f2-baseline": f"{DAY}-tp-groq-f2-baseline", "f2-final": f"{DAY}-tp-groq-f2-final"}
QUEUE_RUNS = {"groq-g2": "20261213-groq-g2", "groq-g1": "20261213-groq-g1", "groq-g0": "20261213-groq-g0"}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*a: str) -> str:
    return subprocess.run(["git", *a], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()


def manifest(run_id: str) -> dict | None:
    p = REPORTS / run_id / "manifest.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def done(run_id: str) -> int:
    p = REPORTS / run_id / "raw" / "items.jsonl"
    if not p.exists():
        return 0
    ok = {json.loads(x).get("item_id") for x in p.read_text(encoding="utf-8").splitlines()
          if x.strip() and not json.loads(x).get("error")}  # fmt: skip
    return len(ok)


def tokens(run_id: str) -> tuple[int, int, int]:
    """(real tokens, replayed tokens, calls) from raw/calls.jsonl, as the provider reported them."""
    p = REPORTS / run_id / "raw" / "calls.jsonl"
    real = replayed = n = 0
    if p.exists():
        for x in p.read_text(encoding="utf-8").splitlines():
            if not x.strip():
                continue
            c = json.loads(x)
            t = int(c.get("tokens_in") or 0) + int(c.get("tokens_out") or 0)
            n += 1
            if c.get("replayed"):
                replayed += t
            else:
                real += t
    return real, replayed, n


def preflight() -> int:
    if PLAN.exists():
        print(f"{PLAN.name} exists; ids unchanged")
        return 0
    frozen = json.loads(git("show", "eval-freeze:evaluation/configs/items/groq55.json"))
    cur = json.loads((CONFIGS / "items" / "groq55.json").read_text(encoding="utf-8"))
    if frozen["ids"] != cur["ids"] or frozen["seed"] != cur["seed"]:
        print("groq55.json differs from the eval-freeze tag: stop and report")
        return 1
    split = json.loads((CONFIGS / "f2_split.json").read_text(encoding="utf-8"))
    sets = json.loads((CONFIGS / "items" / "item_sets.json").read_text(encoding="utf-8"))
    plan = {
        "written": git("log", "-1", "--format=%cI"), "git_sha": git("rev-parse", "HEAD"),
        "eval_freeze_tag": git("rev-parse", "eval-freeze^{commit}"),
        "provider": "groq", "generator": "openai/gpt-oss-120b",
        "embeddings": "gemini:gemini-embedding-001",
        "option": "(b) F2 confirmation (30 items) then G-2, G-1, G-0 on 55 items",
        "seed": cur["seed"], "groq55_ids": cur["ids"], "groq55_n": len(cur["ids"]),
        "groq55_sha256": sha(CONFIGS / "items" / "groq55.json"),
        "groq55_equals_eval_freeze": True,
        "headline27_ids": sets["sets"].get("headline27") or sets["sets"].get("headline"),
        "f2_sample_ids": split["sample"], "f2_sample_n": len(split["sample"]),
        "f2_split_sha256": sha(CONFIGS / "f2_split.json"),
        "testset_sha256": sha(REPO / "data" / "subjects" / "dsa" / "eval" / "testset.jsonl"),
        "order": ["f2-final", "groq-g2", "groq-g1", "groq-g0", "f2-baseline"],
        "no_wait_daily": "a daily limit stops the run cleanly; one pass per day",
    }  # fmt: skip
    PLAN.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {PLAN.name}: {plan['groq55_n']} ids, seed {plan['seed']}, {plan['f2_sample_n']} F2 ids")
    return 0


def status() -> int:
    rows = [("f2-final", F2_STEPS["f2-final"], 30)] + [(k, v, 55) for k, v in QUEUE_RUNS.items()] + [
        ("f2-baseline", F2_STEPS["f2-baseline"], 30)]
    tot_real = 0
    for name, rid, total in rows:
        m = manifest(rid)
        real, rep, n = tokens(rid)
        tot_real += real
        st = (m or {}).get("status") or ("not started" if m is None else "running/stopped")
        print(f"{name:12s} {rid:34s} {done(rid):3d}/{total}  {st:34s} real {real:7d} tok, replayed {rep:7d}, calls {n}")
    print(f"real Groq tokens so far (provider-reported, all steps): {tot_real}")
    return 0


def run_step(args: list[str]) -> int:
    print("[run ]", " ".join(args[3:]), flush=True)
    return subprocess.call(["uv", "run", "--project", "apps/api", "--group", "eval", "python", *args], cwd=REPO)


def limit_hit(run_id: str) -> bool:
    m = manifest(run_id)
    return bool(m) and "daily limit" in str(m.get("status", ""))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preflight", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.preflight:
        return preflight()
    if a.status:
        return status()
    if not PLAN.exists():
        print("run --preflight first: the item ids must be recorded before any call")
        return 1
    def f2(name: str) -> int | None:
        """Run or resume one F2 step; None when it is complete, else the code to stop with."""
        rid = F2_STEPS[name]
        m = manifest(rid)
        if m and m.get("status") == "complete":
            print(f"[skip] {name}: complete")
            return None
        cmd = ["scripts/token_profile.py", "--run-id", rid, "--baseline", *PROVIDER]
        if name == "f2-final":
            for o in FINAL_OPTS:
                cmd += ["--opt", o]
        if m:
            cmd.append("--resume")
        rc = run_step(cmd)
        m = manifest(rid) or {}
        print(f"[done] {name}: status {m.get('status')}, exit {rc}, {done(rid)}/30", flush=True)
        if m.get("status") == "complete" and rc == 0:
            return None
        print("stopping for today (daily limit, partial run or error); resume tomorrow")
        return 0 if limit_hit(rid) else (rc or 2)

    # Order (changed before any call, see the plan file): F2 final, G-2, G-1, G-0, then the
    # optional F2 baseline confirmation.
    stop = f2("f2-final")
    if stop is not None:
        return stop
    rc = subprocess.call(["uv", "run", "--project", "apps/api", "--group", "eval", "python",
                          "scripts/eval_queue.py", "--stage", "4"], cwd=REPO)  # fmt: skip
    if any((manifest(r) or {}).get("status") != "complete" for r in QUEUE_RUNS.values()):
        status()
        return rc
    stop = f2("f2-baseline")  # optional confirmation, last
    status()
    return rc if stop is None else stop


if __name__ == "__main__":
    sys.exit(main())
