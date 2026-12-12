"""F3 step 5: compare the test set's gold labels with an independent annotation.

    # measure agreement (writes evaluation/reports/<run-id>/)
    uv run --project apps/api python scripts/gold_label_agreement.py measure \
        --run-id 20261212-gold-label-check --annotation <annotator.jsonl> \
        --annotator-input <blind input.md> --annotator "<who/what annotated>"

    # apply a written adjudication (keeps testset.v1.jsonl, rewrites testset.jsonl)
    uv run --project apps/api python scripts/gold_label_agreement.py adjudicate \
        --run-id 20261212-gold-label-check --decisions <adjudication.jsonl>

The annotation is JSONL with {id, gold_concepts, gold_prerequisites, reason}. The annotator
saw only the concept list and the question texts (no labels, categories or edges); the input it
saw is copied into raw/ next to its output so the check can be repeated.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from evaluation.gold_agreement import apply_adjudication, compare  # noqa: E402

REPORTS = REPO / "evaluation" / "reports"
TESTSET = REPO / "data" / "subjects" / "dsa" / "eval" / "testset.jsonl"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )


def sha16(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def git_sha() -> str:
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True, check=True
        ).stdout.strip()
        return sha + ("+dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def fmt(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def summary_md(result: dict[str, Any], manifest: dict[str, Any]) -> str:
    lines = [
        f"# Gold-label independent check: {manifest['run_id']}",
        "",
        f"Annotator: {manifest['annotator']['description']} (an LLM, not a human).",
        f"Items: {manifest['items']}. Failed items: {manifest['failed_items']}.",
        "",
        "Exact = the same set of concept ids. Kappa is Cohen's kappa on the set as one label.",
        "",
        "| Scope | Field | n | Exact agreement | Any overlap | Mean Jaccard | Cohen's kappa |",
        "|---|---|---|---|---|---|---|",
    ]
    scopes = [("All items", result["overall"]), (result["subset"]["category"], result["subset"])]
    scopes += [(f"category: {k}", v) for k, v in result["by_category"].items()]
    for name, block in scopes:
        for field in ("concepts", "prerequisites"):
            s = block[field]
            lines.append(
                f"| {name} | {field} | {s['n']} | {fmt(s['exact_agreement'])} | "
                f"{fmt(s['any_overlap'])} | {fmt(s['mean_jaccard'])} | {fmt(s['kappa'])} |"
            )
    lines += ["", f"## Disagreements ({len(result['disagreements'])})", ""]
    lines += ["| id | category | field | original | annotator | annotator's reason |"]
    lines += ["|---|---|---|---|---|---|"]
    for d in result["disagreements"]:
        for field, key in (("concepts", "concepts"), ("prerequisites", "prerequisites")):
            if not d[f"{key}_agree"]:
                lines.append(
                    f"| {d['id']} | {d['category']} | {field} | "
                    f"{', '.join(d['original_' + key]) or '-'} | "
                    f"{', '.join(d['annotator_' + key]) or '-'} | "
                    f"{str(d['annotator_reason']).replace('|', '/')} |"
                )
    return "\n".join(lines) + "\n"


def measure(args: argparse.Namespace) -> None:
    out = REPORTS / args.run_id
    raw = out / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    annotation = Path(args.annotation)
    shutil.copyfile(annotation, raw / "annotator.jsonl")
    if args.annotator_input:
        shutil.copyfile(Path(args.annotator_input), raw / "annotator_input.md")
    if args.annotator_prompt:
        shutil.copyfile(Path(args.annotator_prompt), raw / "annotator_prompt.md")
    original = read_jsonl(TESTSET)
    annotated = read_jsonl(raw / "annotator.jsonl")
    result = compare(original, annotated)
    write_jsonl(raw / "items.jsonl", result["items"])
    manifest = {
        "run_id": args.run_id,
        "kind": "gold_label_check",
        "date": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "git_sha": git_sha(),
        "testset": str(TESTSET.relative_to(REPO)).replace("\\", "/"),
        "testset_sha16": sha16(TESTSET),
        "annotator": {
            "kind": "llm",
            "description": args.annotator,
            "input_sha16": sha16(raw / "annotator_input.md")
            if (raw / "annotator_input.md").exists()
            else None,
            "prompt_sha16": sha16(raw / "annotator_prompt.md")
            if (raw / "annotator_prompt.md").exists()
            else None,
            "saw": "concept ids with one-line descriptions and the question texts only",
        },
        "llm_calls_by_this_script": 0,
        "items": len(original),
        "failed_items": len(original) - len(annotated),
        "label_unit": "set of concept ids compared as one categorical label",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    summary = {k: v for k, v in result.items() if k != "items"}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (out / "summary.md").write_text(summary_md(result, manifest), encoding="utf-8")
    o, s = result["overall"], result["subset"]
    print(
        f"items={len(original)} disagreements={len(result['disagreements'])} "
        f"kappa concepts={fmt(o['concepts']['kappa'])} prereqs={fmt(o['prerequisites']['kappa'])} "
        f"subset({s['category']}) prereqs={fmt(s['prerequisites']['kappa'])}"
    )
    print(f"wrote {out}")


def adjudicate(args: argparse.Namespace) -> None:
    out = REPORTS / args.run_id
    decisions = read_jsonl(Path(args.decisions))
    original = read_jsonl(TESTSET)
    v1 = TESTSET.with_name("testset.v1.jsonl")
    if v1.exists():
        if read_jsonl(v1) != original and not args.reapply:
            raise SystemExit(
                f"{v1.name} exists and differs from {TESTSET.name}; pass --reapply to "
                "adjudicate against testset.v1.jsonl again"
            )
        original = read_jsonl(v1)
    else:
        shutil.copyfile(TESTSET, v1)
    updated, changed = apply_adjudication(original, decisions)
    write_jsonl(TESTSET, updated)
    shutil.copyfile(Path(args.decisions), out / "adjudication.jsonl")
    log = {
        "date": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "decisions": len(decisions),
        "updated_items": changed,
        "kept_items": [d["id"] for d in decisions if d["decision"] == "keep"],
        "original_kept_as": str(v1.relative_to(REPO)).replace("\\", "/"),
    }
    (out / "adjudication_summary.json").write_text(
        json.dumps(log, indent=2) + "\n", encoding="utf-8"
    )
    print(f"decisions={len(decisions)} updated={len(changed)}: {', '.join(changed)}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("measure")
    m.add_argument("--run-id", required=True)
    m.add_argument("--annotation", required=True)
    m.add_argument("--annotator-input")
    m.add_argument("--annotator-prompt", help="the task text the annotator was given")
    m.add_argument("--annotator", required=True, help="who annotated, e.g. model and harness")
    a = sub.add_parser("adjudicate")
    a.add_argument("--run-id", required=True)
    a.add_argument("--decisions", required=True)
    a.add_argument("--reapply", action="store_true")
    args = p.parse_args()
    if args.cmd == "measure":
        measure(args)
    else:
        adjudicate(args)


if __name__ == "__main__":
    main()
