"""Check local Ollama chat models: can thinking be switched off, and how fast do they generate?

    uv run --project apps/api python scripts/ollama_model_check.py qwen3:4b qwen3:4b-instruct ...

For each model (one at a time, so they do not share the 4 GB GPU):
1. POST /api/show: `thinking.values` (the docs: models that cannot disable thinking fall back to
   their lowest level when sent `think: false`) and the parameter count / quantisation.
2. A load request (empty prompt) to time the cold load.
3. The same fixed prompt `--repeats` times with `think: false`: wall time, prompt and output token
   counts, generation speed from Ollama's own `eval_count / eval_duration`, and whether any
   reasoning came back (in `message.thinking`, or as <think> text in the answer).
Raw replies go to evaluation/reports/<run-id>/raw/<model>.jsonl with a manifest.json. Whether the
answers are usable is judged on real tutor turns (scripts/token_profile.py --provider ollama).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

REPO = Path(__file__).resolve().parents[1]
REPORTS = REPO / "evaluation" / "reports"
PROMPT = (
    "Explain in about 120 words why a recursive function without a base case crashes, "
    "and what the call stack has to do with it."
)


def safe(name: str) -> str:
    return name.replace(":", "_").replace("/", "_")


def check(base: str, model: str, repeats: int, num_ctx: int) -> dict[str, Any]:
    with httpx.Client(timeout=900) as http:
        show = http.post(f"{base}/api/show", json={"model": model}).json()
        details = show.get("details") or {}
        t0 = time.monotonic()
        http.post(
            f"{base}/api/generate",
            json={"model": model, "prompt": "", "keep_alive": "10m"},
        )
        load_s = time.monotonic() - t0
        runs = []
        for _ in range(repeats):
            t0 = time.monotonic()
            body = http.post(
                f"{base}/api/chat",
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": PROMPT}],
                    "stream": False,
                    "think": False,
                    "keep_alive": "10m",
                    "options": {
                        "temperature": 0.2,
                        "num_predict": 600,
                        "num_ctx": num_ctx,
                    },
                },
            ).json()
            wall = time.monotonic() - t0
            msg = body.get("message") or {}
            content = str(msg.get("content") or "")
            thinking = str(msg.get("thinking") or "")
            eval_ns = int(body.get("eval_duration") or 0)
            runs.append({
                "wall_s": round(wall, 2),
                "prompt_tokens": body.get("prompt_eval_count"),
                "output_tokens": body.get("eval_count"),
                "tokens_per_s": round(body["eval_count"] / (eval_ns / 1e9), 2)
                if eval_ns and body.get("eval_count") else None,
                "thinking_chars": len(thinking),
                "think_tag_in_answer": "<think>" in content,
                "answer_chars": len(content),
                "done_reason": body.get("done_reason"),
                "answer": content,
            })  # fmt: skip
        ps = http.get(f"{base}/api/ps").json()
    loaded = next(
        (m for m in ps.get("models", []) if m.get("name", "").startswith(model)), {}
    )
    return {
        "model": model,
        "thinking_values": (show.get("thinking") or {}).get("values"),
        "parameter_size": details.get("parameter_size"),
        "quantization": details.get("quantization_level"),
        "size_bytes": loaded.get("size"),
        "size_vram_bytes": loaded.get("size_vram"),
        "load_s": round(load_s, 2),
        "runs": runs,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("models", nargs="+")
    p.add_argument("--base-url", default="http://localhost:11434")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--num-ctx", type=int, default=8192)
    p.add_argument("--run-id")
    args = p.parse_args()
    run_id = args.run_id or f"{dt.date.today():%Y%m%d}-ollama-models"
    out = REPORTS / run_id
    (out / "raw").mkdir(parents=True, exist_ok=True)
    version = (
        httpx.get(f"{args.base_url}/api/version", timeout=10).json().get("version")
    )
    summary = []
    for model in args.models:
        print(f"{model} ...", flush=True)
        res = check(args.base_url, model, args.repeats, args.num_ctx)
        (out / "raw" / f"{safe(model)}.jsonl").write_text(
            "".join(json.dumps({"model": model, **r}) + "\n" for r in res["runs"]),
            encoding="utf-8",
        )
        speeds = [r["tokens_per_s"] for r in res["runs"] if r["tokens_per_s"]]
        row = {k: v for k, v in res.items() if k != "runs"}
        row.update(
            median_tokens_per_s=sorted(speeds)[len(speeds) // 2] if speeds else None,
            median_wall_s=sorted(r["wall_s"] for r in res["runs"])[
                len(res["runs"]) // 2
            ],
            reasoning_returned=any(
                r["thinking_chars"] or r["think_tag_in_answer"] for r in res["runs"]
            ),
        )
        summary.append(row)
        print(f"  {json.dumps(row)}")
    manifest = {
        "run_id": run_id,
        "kind": "ollama_model_check",
        "date": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "ollama_version": version,
        "prompt": PROMPT,
        "options": {
            "think": False,
            "temperature": 0.2,
            "num_predict": 600,
            "num_ctx": args.num_ctx,
        },
        "repeats": args.repeats,
        "models": summary,
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
