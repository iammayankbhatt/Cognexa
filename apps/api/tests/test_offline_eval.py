"""Offline F2 flag evaluation (evaluation/offline_eval.py, scripts/offline_eval.py) on a source
run made with the fake provider and the in-memory graph (a pipeline check, not a result)."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, str]:
    tp = load("token_profile")
    off = load("offline_eval")
    for mod in (tp, off):
        monkeypatch.setattr(mod, "REPORTS", tmp_path)
        monkeypatch.setattr(mod, "REPLAY", tmp_path / "replay")
    for key in ("LLM_PRIMARY_PROVIDER", "LLM_FALLBACK_PROVIDER", "EMBEDDING_PROVIDER"):
        monkeypatch.setenv(key, "fake")
    monkeypatch.setenv("LLM_PRIMARY_MODEL", "fake-model")
    monkeypatch.setenv("EMBEDDING_MODEL", "fake-embedding")
    ids = json.loads(tp.SPLIT.read_text("utf-8"))["sample"][:4]
    args = tp.build_parser().parse_args(
        ["--run-id", "src", "--offline", "--baseline", "--ids", *ids]
    )
    assert asyncio_run(tp.run(args)) == 0
    return off, "src"


def asyncio_run(coro: Any) -> Any:
    import asyncio

    return asyncio.new_event_loop().run_until_complete(coro)


def offline(off: Any, src: str, run_id: str, *opts: str) -> tuple[dict, dict, list]:  # type: ignore[type-arg]
    ns = argparse.Namespace(
        source=src, label="x", run_id=run_id, opt=list(opts), history_turns=0,
        embeddings="record", embedding_provider=None, embedding_model=None, offline=True,
        tolerance_pp=2.0,
    )  # fmt: skip
    assert asyncio_run(off.run(ns)) == 0
    d = off.REPORTS / run_id
    rows = [json.loads(x) for x in (d / "raw" / "items.jsonl").read_text("utf-8").splitlines()]
    return (
        json.loads((d / "manifest.json").read_text("utf-8")),
        json.loads((d / "summary.json").read_text("utf-8")),
        rows,
    )


def test_trim_shrinks_prompts_and_needs_real_calls_for_accuracy(source: tuple[Any, str]) -> None:
    off, src = source
    manifest, summary, rows = offline(off, src, "o-trim", "opt_prompt_trim=true")
    assert manifest["llm_calls"] == 0 and manifest["changed_options"] == ["opt_prompt_trim"]
    b, c = summary["baseline"], summary["candidate"]
    assert c["prompt_tokens_est_mean"]["classifier"] < b["prompt_tokens_est_mean"]["classifier"]
    assert c["prompt_tokens_est_mean"]["answer"] < b["prompt_tokens_est_mean"]["answer"]
    assert summary["quality_decided_offline"] is False
    assert summary["acceptance"]["accepted"] is None
    # retrieval is unchanged by a prompt flag
    assert all(r["baseline"]["contexts"] == r["candidate"]["contexts"] for r in rows)


def test_intent_budget_is_decided_offline(source: tuple[Any, str]) -> None:
    off, src = source
    _, summary, rows = offline(off, src, "o-budget", "opt_intent_budget=true")
    assert summary["quality_decided_offline"] is True
    assert summary["acceptance"]["accepted"] in (True, False)
    for r in rows:
        assert r["candidate"]["context_tokens"] <= max(r["candidate"].get("budget_tokens", 0), 0) or \
            not r["candidate"]["contexts"]  # fmt: skip
    # the classifier prompt does not change
    assert all(
        r["baseline"]["prompt_tokens_est"]["classifier"]
        == r["candidate"]["prompt_tokens_est"]["classifier"]
        for r in rows
    )


def test_skip_decides_items_without_the_classifier(source: tuple[Any, str]) -> None:
    off, src = source
    _, summary, rows = offline(
        off, src, "o-skip",
        "opt_skip_classifier_when_confident=true", "skip_min_similarity=0.0",
        "skip_min_margin=0.0", "skip_embedding_model=fake:fake-embedding",
    )  # fmt: skip
    skipped = [r["candidate"] for r in rows if r["candidate"]["classifier_skipped"]]
    for r in skipped:
        assert r["prompt_tokens_est"]["classifier"] == 0 and len(r["matched"]) == 1
    assert summary["candidate"]["classifier_skipped"] == len(skipped)
    assert summary["quality_decided_offline"] is True
