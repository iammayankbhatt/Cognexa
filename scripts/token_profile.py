"""Token profile: run a fixed sample of the test set through GraphRAG and record every model call.

    uv run --project apps/api python scripts/token_profile.py --make-split          # once
    uv run --project apps/api python scripts/token_profile.py --label baseline --baseline \
        --embedding-provider gemini --embedding-model gemini-embedding-001 --tpm 7000
    uv run --project apps/api python scripts/token_profile.py --label shortlist --baseline \
        --opt opt_catalogue_shortlist=true ...
    uv run --project apps/api python scripts/token_profile.py --run-id <id> --resume

What it does (Finish Mode F2, CLAUDE.md §10):
- Items: the stratified `sample` (30) of evaluation/configs/f2_split.json, or all `report` items
  with --all. `dev` items are never profiled here (they tune thresholds only).
- Each item is one tutoring turn of the real pipeline (same code as /tutor): the classifier, the
  agentic controller (on by default, like production), the answer. Response cache off. A new
  student (no mastery), so every prerequisite counts as weak.
- Writes evaluation/reports/<run-id>/raw/calls.jsonl (one line per model call: role, provider,
  model, provider-reported and estimated tokens, cached and reasoning tokens, latency),
  raw/items.jsonl (one line per item attempt: concepts, retrieved chunk ids, the trace, the
  answer, errors), manifest.json and summary.json.
- --resume continues a run; finished items are skipped, failed ones are tried again and every
  attempt stays in the raw files. A provider's daily limit stops the run cleanly (status
  "partial"); resume it the next day.
- --retrieval-only stops each turn before the answer call: concept accuracy and prerequisite hit
  rate are decided before it, so per-optimisation quality checks cost far fewer tokens.
- --tpm / --rpm throttle to the provider's per-minute limits, from the calls' reported tokens.
- --history-turns K gives each item the K previous sample items as earlier turns of the chat
  (answers from --history-from <run-id>, else the reference answers), to measure history cost.
Fake-provider runs are pipeline checks only and are labelled so in the manifest.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import dataclasses
import datetime as dt
import json
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evaluation.ragas_eval import override_providers  # noqa: E402
from evaluation.token_stats import latest_items, make_split, summarise_run  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.db.repositories import DEFAULT_APP_SETTINGS  # noqa: E402
from app.graph.driver import create_driver  # noqa: E402
from app.graph.memory import InMemoryGraph  # noqa: E402
from app.graph.repository import GraphRepository  # noqa: E402
from app.llm.embeddings import get_embedding_provider  # noqa: E402
from app.llm.errors import LLMError  # noqa: E402
from app.llm.registry import PROVIDER_IDS, build_router  # noqa: E402
from app.llm.types import LLMResult, Message  # noqa: E402
from app.tutor.catalogue import CatalogueCache  # noqa: E402
from app.tutor.classify import CLASSIFIER_MAX_TOKENS  # noqa: E402
from app.tutor.controller import CONTROLLER_MAX_TOKENS  # noqa: E402
from app.tutor.options import TutorOptions  # noqa: E402
from app.tutor.pipeline import DoneEvent, TurnInput, TutorPipeline  # noqa: E402

TESTSET = REPO / "data" / "subjects" / "dsa" / "eval" / "testset.jsonl"
SPLIT = REPO / "evaluation" / "configs" / "f2_split.json"
REPORTS = REPO / "evaluation" / "reports"
DEV_N, SAMPLE_N, SPLIT_SEED = 25, 30, 2026
RETRIES = 3
RETRY_WAIT_S = 65.0
DAILY_LIMIT_MARKERS = ("per day", "(TPD)", "(RPD)", "daily")
ROUTER_PATIENCE = {"llm_max_attempts": 6, "llm_backoff_max_s": 30.0, "llm_breaker_threshold": 12}


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def load_testset() -> list[dict[str, Any]]:
    return [json.loads(x) for x in TESTSET.read_text(encoding="utf-8").splitlines() if x.strip()]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def git_sha() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True
        )
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=REPO, capture_output=True, text=True, check=True,
        ).stdout.strip()  # fmt: skip
        return out.stdout.strip() + ("+dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def parse_opts(base: TutorOptions, pairs: list[str], baseline: bool) -> TutorOptions:
    """--baseline turns every flag off; --opt name=value then sets single options."""
    opts = base
    if baseline:
        opts = opts.with_(**{n: False for n in TutorOptions.flag_names()})
    kinds = {f.name: type(getattr(base, f.name)) for f in dataclasses.fields(TutorOptions)}
    for pair in pairs:
        name, _, raw = pair.partition("=")
        name = name.strip().lower()
        if name not in kinds:
            raise SystemExit(f"unknown option {name!r}; known: {', '.join(sorted(kinds))}")
        kind = kinds[name]
        value: Any
        if kind is bool:
            value = raw.strip().lower() in ("1", "true", "on", "yes")
        elif kind in (int, float, str):
            value = kind(raw.strip())
        else:
            value = json.loads(raw)
        opts = opts.with_(**{name: value})
    return opts


def call_record(run_id: str, item: dict[str, Any], attempt: int, n: int, r: LLMResult) -> dict:  # type: ignore[type-arg]
    return {
        "run_id": run_id,
        "item_id": item["id"],
        "category": item["category"],
        "attempt": attempt,
        "call_index": n,
        "role": r.role,
        "provider": r.provider,
        "model": r.model,
        "tokens_in": r.tokens_in,
        "tokens_out": r.tokens_out,
        "usage_reported": r.usage_reported,
        "est_tokens_in": r.est_tokens_in,
        "est_tokens_out": r.est_tokens_out,
        "prompt_chars": r.prompt_chars,
        "completion_chars": r.completion_chars,
        "prompt_messages": r.prompt_messages,
        "cached_tokens": r.cached_tokens,
        "reasoning_tokens": r.reasoning_tokens,
        "latency_ms": r.latency_ms,
        "attempts": r.attempts,
        "fallback_used": r.fallback_used,
    }


class Throttle:
    """Keeps the tokens and requests of the last 60 s under the provider's per-minute limits,
    expecting the next turn to cost about as much as the recent ones."""

    def __init__(self, tpm: int, rpm: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.tpm, self.rpm = tpm, rpm
        self.clock = clock
        self.events: collections.deque[tuple[float, int, int]] = collections.deque()
        self.recent: collections.deque[tuple[int, int]] = collections.deque(maxlen=5)

    def add(self, tokens: int, requests: int) -> None:
        self.events.append((self.clock(), tokens, requests))
        self.recent.append((tokens, requests))

    def delay(self) -> float:
        """Seconds to wait before the next turn (0 when it fits now)."""
        if (not self.tpm and not self.rpm) or not self.events:
            return 0.0
        now = self.clock()
        while self.events and now - self.events[0][0] >= 60:
            self.events.popleft()
        if not self.events:
            return 0.0
        exp_t = max(t for t, _ in self.recent)
        exp_r = max(r for _, r in self.recent)
        used_t = sum(t for _, t, _ in self.events)
        used_r = sum(r for _, _, r in self.events)
        if (self.tpm and used_t + exp_t > self.tpm) or (self.rpm and used_r + exp_r > self.rpm):
            return 60 - (now - self.events[0][0]) + 0.5
        return 0.0

    async def wait(self) -> None:
        delay = self.delay()
        if delay > 0:  # one wait frees the oldest event; check once more after it
            await asyncio.sleep(delay)
            await asyncio.sleep(self.delay())


async def run(args: argparse.Namespace) -> int:
    items_all = load_testset()
    if args.make_split:
        SPLIT.parent.mkdir(parents=True, exist_ok=True)
        if SPLIT.exists() and not args.force:
            print(f"{rel(SPLIT)} exists (use --force to remake it)")
            return 1
        split = make_split(items_all, DEV_N, SAMPLE_N, SPLIT_SEED)
        SPLIT.write_text(json.dumps(split, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {rel(SPLIT)}: dev {len(split['dev'])}, "
              f"report {len(split['report'])}, sample {len(split['sample'])}")  # fmt: skip
        return 0
    split = json.loads(SPLIT.read_text(encoding="utf-8"))

    run_id = args.run_id or f"{dt.date.today():%Y%m%d}-tp-{args.label}"
    run_dir = REPORTS / run_id
    raw = run_dir / "raw"
    manifest_path = run_dir / "manifest.json"
    if manifest_path.exists() and not args.resume:
        print(f"{rel(run_dir)} exists: use --resume to continue it")
        return 1
    previous = json.loads(manifest_path.read_text(encoding="utf-8")) if args.resume and \
        manifest_path.exists() else None  # fmt: skip
    if previous is not None:
        # a resumed run keeps its original configuration
        args = argparse.Namespace(**{**vars(args), **previous["cli"], "resume": True})
    raw.mkdir(parents=True, exist_ok=True)

    # Free tiers allow fewer tokens per minute than one turn uses, so a call can meet a 429: wait
    # it out (up to ROUTER_PATIENCE) instead of failing the turn and paying for it twice.
    settings = override_providers(Settings(), args).model_copy(update=ROUTER_PATIENCE)
    base = TutorOptions.from_settings(settings)
    options = parse_opts(base, args.opt or [], args.baseline)
    llm = build_router(settings)
    embedder = get_embedding_provider(settings)
    by_id = {i["id"]: i for i in items_all}
    ids = split["report"] if args.all else split["sample"]
    if args.ids:
        ids = [i for i in ids if i in set(args.ids)]
    items = [by_id[i] for i in ids]
    history_answers: dict[str, str] = {}
    if args.history_turns:
        src = REPORTS / args.history_from / "raw" / "items.jsonl" if args.history_from else None
        if src is not None:
            for r in latest_items(read_jsonl(src)).values():
                if r.get("answer"):
                    history_answers[str(r["item_id"])] = str(r["answer"])

    driver = None
    if args.offline:
        graph: Any = InMemoryGraph.from_subject("dsa")
        source = "offline in-memory graph (source files)"
    else:
        driver = create_driver(settings)
        graph = GraphRepository(driver)
        source = "dev Neo4j"
    pipeline = TutorPipeline(
        graph=graph,
        llm=llm,
        embedder=embedder,
        vectors=None,
        catalogues=CatalogueCache(),
        cache=None,
        classify_threshold=settings.classify_threshold,
        context_budget=settings.context_token_budget,
        plain_top_k=settings.plain_rag_top_k,
        options=options,
    )
    max_tokens = min(int(DEFAULT_APP_SETTINGS["quota.student"]["max_output_tokens"]), 2000)
    fake = any(p.name == "fake" for p in llm.providers)
    started_at = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    manifest: dict[str, Any] = previous or {
        "run_id": run_id,
        "kind": "token_profile",
        "started": started_at,
        "git_sha": git_sha(),
        "pipeline_check_only": fake,
        "source": source,
        "models": {
            "classifier": f"{llm.providers[0].name}:{llm.providers[0].model}",
            "controller": f"{llm.providers[0].name}:{llm.providers[0].model}",
            "generator": f"{llm.providers[0].name}:{llm.providers[0].model}",
            "fallback": [f"{p.name}:{p.model}" for p in llm.providers[1:]],
            "judge": None,
            "embeddings": f"{embedder.name}:{embedder.model} (dim {embedder.dim})",
        },
        "temperature": {"classifier": 0.0, "controller": 0.0, "answer": 0.2},
        "seed": None,
        "max_tokens": {
            "classifier": CLASSIFIER_MAX_TOKENS,
            "controller": CONTROLLER_MAX_TOKENS,
            "answer": max_tokens,
        },
        "retrieval_mode": "graphrag",
        "agentic": not args.no_agentic,
        "retrieval_only": args.retrieval_only,
        "response_cache": False,
        "student": "new (no mastery)",
        "context_token_budget": settings.context_token_budget,
        "classify_threshold": settings.classify_threshold,
        "history_turns": args.history_turns,
        "history_from": args.history_from,
        "options": options.as_dict(),
        "flags_on": [n for n in TutorOptions.flag_names() if getattr(options, n)],
        "item_set": "report (all non-dev items)" if args.all else "sample",
        "split_file": rel(SPLIT),
        "throttle": {"tpm": args.tpm, "rpm": args.rpm},
        "router": ROUTER_PATIENCE,
        "cli": {k: v for k, v in vars(args).items() if k not in ("resume", "run_id", "make_split")},
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    items_path, calls_path = raw / "items.jsonl", raw / "calls.jsonl"
    done_ids = {k for k, r in latest_items(read_jsonl(items_path)).items() if not r.get("error")}
    attempts = collections.Counter(str(r["item_id"]) for r in read_jsonl(items_path))
    todo = [i for i in items if i["id"] not in done_ids]
    print(f"run {run_id}: {len(items)} items, {len(todo)} to do, flags on: "
          f"{manifest['flags_on'] or 'none'} ({source})")  # fmt: skip
    throttle = Throttle(args.tpm, args.rpm)
    status = "complete"
    order = [i["id"] for i in items]
    try:
        with items_path.open("a", encoding="utf-8") as out_items, \
                calls_path.open("a", encoding="utf-8") as out_calls:  # fmt: skip
            for n, item in enumerate(todo, 1):
                history: list[Message] = []
                if args.history_turns:
                    pos = order.index(item["id"])
                    for k in range(args.history_turns, 0, -1):
                        prev = by_id[order[(pos - k) % len(order)]]
                        answer = history_answers.get(prev["id"]) or prev.get("reference_answer", "")
                        history += [Message("user", prev["question"]), Message("assistant", answer)]
                stop = False
                for retry in range(1, RETRIES + 1):
                    await throttle.wait()
                    attempts[item["id"]] += 1
                    attempt = attempts[item["id"]]
                    turn = TurnInput(
                        question=item["question"],
                        history=history,
                        agentic=not args.no_agentic,
                        use_cache=False,
                        max_tokens=max_tokens,
                        answer=not args.retrieval_only,
                    )
                    t0 = time.monotonic()
                    record: dict[str, Any] = {
                        "run_id": run_id,
                        "item_id": item["id"],
                        "category": item["category"],
                        "attempt": attempt,
                        "question": item["question"],
                        "gold_concepts": item["gold_concepts"],
                        "gold_prerequisites": item["gold_prerequisites"],
                        "history_turns": args.history_turns,
                    }
                    error: str | None = None
                    final: DoneEvent | None = None
                    try:
                        async for event in pipeline.run(turn):
                            if isinstance(event, DoneEvent):
                                final = event
                    except LLMError as e:
                        error = str(e)[:500]
                    latency = int((time.monotonic() - t0) * 1000)
                    for k, call in enumerate(turn.calls):
                        out_calls.write(
                            json.dumps(call_record(run_id, item, attempt, k, call)) + "\n"
                        )
                    out_calls.flush()
                    throttle.add(
                        sum(c.tokens_in + c.tokens_out - c.cached_tokens for c in turn.calls),
                        len(turn.calls),
                    )
                    if final is not None:
                        t = final.trace
                        record.update(
                            latency_ms=latency,
                            is_on_topic=t.is_on_topic,
                            intent=t.intent,
                            classification_path=t.classification_path,
                            classifier_skipped=t.classifier_skipped,
                            classifier_error=t.classifier_error,
                            on_topic_override=t.on_topic_override,
                            shortlist=t.shortlist,
                            matched=[m.id for m in t.matched],
                            concepts=[
                                {"id": c.id, "role": c.role, "depth": c.depth} for c in t.concepts
                            ],
                            contexts=[
                                {
                                    "id": c.id,
                                    "concept_id": c.concept_id,
                                    "kind": c.kind,
                                    "tokens": c.tokens,
                                }
                                for c in t.chunks
                            ],
                            context_tokens=t.used_tokens,
                            budget_tokens=t.budget_tokens,
                            controller=[s.action for s in t.controller],
                            diagnostic=t.diagnostic,
                            answered=final.answer is not None,
                            answer=final.content,
                            trace=t.model_dump(mode="json"),
                        )
                        if t.classifier_error:
                            # The classifier failed (e.g. a 429 outlasting the retries) and the
                            # hybrid fallback answered: that is not the configuration being
                            # measured, so the attempt counts as failed and is tried again.
                            error = f"classifier failed: {t.classifier_error}"
                            record["error"] = error
                            final = None
                    else:
                        record.update(latency_ms=latency, error=error or "no result")
                    out_items.write(json.dumps(record) + "\n")
                    out_items.flush()
                    if final is not None:
                        break
                    if error and any(m in error for m in DAILY_LIMIT_MARKERS):
                        print(f"  daily limit reached at {item['id']}: stopping (resume later)")
                        status, stop = "partial: provider daily limit", True
                        break
                    if retry < RETRIES:
                        print(f"  {item['id']} failed ({error}); waiting {RETRY_WAIT_S:.0f} s")
                        await asyncio.sleep(RETRY_WAIT_S)
                if stop:
                    break
                if n % 5 == 0 or n == len(todo):
                    print(f"  {n}/{len(todo)}")
    finally:
        if driver is not None:
            await driver.close()
        for p in llm.providers:
            await p.aclose()
        await embedder.aclose()

    finals = list(latest_items(read_jsonl(items_path)).values())
    final_ids = {str(r["item_id"]) for r in finals}
    missing = [i for i in ids if i not in final_ids]
    summary = summarise_run(finals, read_jsonl(calls_path))
    if status == "complete" and (missing or summary["failed"]):
        status = "partial: some items failed"
    manifest.update(
        finished=dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        status=status,
        items_planned=len(ids),
        items_finished=len(finals) - summary["failed"],
        items_failed=summary["failed"],
        items_not_run=len(missing),
        attempts_total=sum(attempts.values()),
    )
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    q = summary["quality"]
    print(f"{status}. tokens/turn in {summary['tokens_in']['mean']}, out "
          f"{summary['tokens_out']['mean']}; acc@1 {q['concept_accuracy@1']['rate']}, "
          f"PHR {q['prerequisite_hit_rate']['rate']}")  # fmt: skip
    return 0 if status == "complete" else 3


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument(
        "--make-split", action="store_true", help="write evaluation/configs/f2_split.json"
    )
    p.add_argument("--force", action="store_true")
    p.add_argument("--label", default="run", help="run id suffix: <date>-tp-<label>")
    p.add_argument("--run-id")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--all", action="store_true", help="all report items instead of the sample")
    p.add_argument("--ids", nargs="*")
    p.add_argument("--baseline", action="store_true", help="every OPT flag off")
    p.add_argument("--opt", action="append", help="option=value, e.g. opt_prompt_trim=true")
    p.add_argument("--no-agentic", action="store_true")
    p.add_argument(
        "--retrieval-only",
        action="store_true",
        help="classifier, retrieval and controller only: no answer call (quality checks)",
    )
    p.add_argument("--history-turns", type=int, default=0)
    p.add_argument("--history-from", help="run id whose answers become earlier turns")
    p.add_argument("--provider", choices=PROVIDER_IDS)
    p.add_argument("--model")
    p.add_argument("--judge-provider", choices=PROVIDER_IDS)
    p.add_argument("--judge-model")
    p.add_argument("--embedding-provider", choices=("fake", "gemini", "ollama"))
    p.add_argument("--embedding-model")
    p.add_argument("--offline", action="store_true", help="in-memory graph instead of Neo4j")
    p.add_argument("--tpm", type=int, default=0, help="tokens per minute to stay under")
    p.add_argument("--rpm", type=int, default=0, help="requests per minute to stay under")
    return p


def main() -> int:
    return asyncio.run(run(build_parser().parse_args()))


if __name__ == "__main__":
    sys.exit(main())
