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
- --classifier-only (= --no-agentic --retrieval-only): only the classifier is called; retrieval
  without the controller, so prerequisite hit rate uses the plain traversal.
- Quick checks follow the evaluation-learner rule (evaluation/learner.py, DEC-085): a new student
  answers a quick check with a fixed reply and the continuation's answer is scored; both turns'
  calls count. Every record says whether a quick check was asked (diagnostic rate per run).
- Replay (evaluation/replay.py, DEC-086, on by default): a call identical to a saved one (same
  provider, model, messages and parameters) reuses the saved reply instead of spending tokens.
  Every reuse is listed in the manifest. --replay-only fails any call that has no saved reply
  (an offline run); --no-replay turns replay off.
Fake-provider runs are pipeline checks only and are labelled so in the manifest.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import dataclasses
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from evaluation.call_guard import GuardedLLM  # noqa: E402
from evaluation.learner import LEARNER_PROFILE, QUICK_CHECK_REPLY, RULE, run_item  # noqa: E402
from evaluation.ragas_eval import override_providers  # noqa: E402
from evaluation.replay import Mode, ReplayEmbeddings, ReplayProvider, ReplayStore  # noqa: E402
from evaluation.token_stats import latest_items, make_split, summarise_run  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.db.repositories import DEFAULT_APP_SETTINGS  # noqa: E402
from app.graph.driver import create_driver  # noqa: E402
from app.graph.memory import InMemoryGraph  # noqa: E402
from app.graph.repository import GraphRepository  # noqa: E402
from app.llm.embeddings import get_embedding_provider  # noqa: E402
from app.llm.errors import LLMError  # noqa: E402
from app.llm.registry import PROVIDER_IDS, build_router, router_for  # noqa: E402
from app.llm.types import LLMResult, Message  # noqa: E402
from app.tutor.catalogue import CatalogueCache  # noqa: E402
from app.tutor.classify import CLASSIFIER_MAX_TOKENS  # noqa: E402
from app.tutor.controller import CONTROLLER_MAX_TOKENS  # noqa: E402
from app.tutor.options import TutorOptions  # noqa: E402
from app.tutor.pipeline import TurnInput, TutorPipeline  # noqa: E402

TESTSET = REPO / "data" / "subjects" / "dsa" / "eval" / "testset.jsonl"
SPLIT = REPO / "evaluation" / "configs" / "f2_split.json"
REPORTS = REPO / "evaluation" / "reports"
REPLAY = REPO / "evaluation" / "replay"
DEV_N, SAMPLE_N, SPLIT_SEED = 25, 30, 2026
RETRIES = 3
RETRY_WAIT_S = 65.0
DAILY_LIMIT_MARKERS = ("per day", "(TPD)", "(RPD)", "daily")
# The breaker is effectively off here: this script paces itself (throttle, daily waits), and an
# open breaker would replace a daily-limit message with "circuit breaker open", hiding it.
ROUTER_PATIENCE = {
    "llm_max_attempts": 6,
    "llm_backoff_max_s": 30.0,
    "llm_breaker_threshold": 10_000,
}
# Tokens one full turn may need (classifier + controller + answer, as the provider counts them)
TURN_TOKENS = 13_000


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def load_testset(path: Path = TESTSET) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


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
    if baseline:  # every flag back to its declared default (off / not sent)
        defaults = {f.name: f.default for f in dataclasses.fields(TutorOptions)}
        opts = opts.with_(**{n: defaults[n] for n in TutorOptions.flag_names()})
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


def call_record(
    run_id: str, item: dict[str, Any], attempt: int, n: int, r: LLMResult, store: ReplayStore | None
) -> dict[str, Any]:
    source = store.source(r.provider, r.model, r.replay_key) if (store and r.replayed) else None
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
        "replayed": r.replayed,
        "replay_key": r.replay_key,
        "replay_source": source,
        "provider_meta": r.provider_meta,
    }


_TRY_AGAIN = re.compile(r"try again in (?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?")
MAX_DAILY_WAIT_S = 8 * 3600


_USAGE = re.compile(r"Limit (\d+), Used (\d+), Requested (\d+)")


def daily_wait_s(error: str) -> float | None:
    """Seconds to wait after a daily-limit message, plus a minute of margin; None when the message
    names no time or the wait would be over 8 hours. The provider's "try again in" covers only the
    refused request, so when the message gives "Limit L, Used U" the wait also covers a whole turn
    (TURN_TOKENS) at the daily refill rate L / 86400 tokens per second."""
    m = _TRY_AGAIN.search(error)
    if m is None or not any(m.groups()):
        return None
    h, mi, sec = (float(g) if g else 0.0 for g in m.groups())
    wait = h * 3600 + mi * 60 + sec
    u = _USAGE.search(error)
    if u is not None:
        limit, used = float(u.group(1)), float(u.group(2))
        wait = max(wait, (used + TURN_TOKENS - limit) / (limit / 86_400))
    wait += 60
    return wait if wait <= MAX_DAILY_WAIT_S else None


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def replay_log(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Every reused call of the run (all attempts), and real vs replayed totals."""
    reused = [c for c in calls if c.get("replayed")]
    real = [c for c in calls if not c.get("replayed")]
    return {
        "calls_real": len(real),
        "calls_replayed": len(reused),
        "tokens_real": sum(int(c["tokens_in"]) + int(c["tokens_out"]) for c in real),
        "tokens_replayed": sum(int(c["tokens_in"]) + int(c["tokens_out"]) for c in reused),
        "reuses": [
            {
                "item_id": c["item_id"],
                "attempt": c["attempt"],
                "call_index": c["call_index"],
                "role": c["role"],
                "provider": c["provider"],
                "model": c["model"],
                "key": c["replay_key"],
                **(c.get("replay_source") or {}),
            }
            for c in reused
        ],
    }


def reported_effort(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """What the provider's responses said about reasoning effort, if anything (any response
    field whose name contains "reasoning_effort"), per role. Empty = not reported."""

    def find(obj: Any) -> list[Any]:
        if isinstance(obj, dict):
            out = [v for k, v in obj.items() if "reasoning_effort" in str(k)]
            for v in obj.values():
                out += find(v)
            return out
        if isinstance(obj, list):
            return [x for v in obj for x in find(v)]
        return []

    seen: dict[str, set[str]] = {}
    for c in calls:
        for value in find(c.get("provider_meta") or {}):
            seen.setdefault(str(c.get("role")), set()).add(str(value))
    return {role: sorted(v) for role, v in seen.items()}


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
    testset_path = TESTSET if not args.testset else REPO / args.testset  # repo-relative
    items_all = load_testset(testset_path)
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
    agentic = not (args.no_agentic or args.classifier_only)
    answer_calls = not (args.retrieval_only or args.classifier_only)
    llm = build_router(settings)
    embedder: Any = get_embedding_provider(settings)
    store: ReplayStore | None = None
    if not args.no_replay:
        store = ReplayStore(REPLAY, run_id)
        mode: Mode = "replay-only" if args.replay_only else "record"
        llm = router_for([ReplayProvider(p, store, mode) for p in llm.providers], settings)
        embedder = ReplayEmbeddings(embedder, store, mode)
    llm = GuardedLLM(llm, raw / "stalls.jsonl")  # harness-only wall-clock call timeout (DEC-099)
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
        "testset": rel(testset_path),
        "testset_sha16": hashlib.sha256(testset_path.read_bytes()).hexdigest()[:16],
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
        "reasoning_effort": {
            "classifier": options.reasoning_effort or "provider default (not sent)",
            "controller": options.reasoning_effort or "provider default (not sent)",
            "answer": "provider default (not sent)",
        },
        "seed": None,
        "max_tokens": {
            "classifier": CLASSIFIER_MAX_TOKENS,
            "controller": CONTROLLER_MAX_TOKENS,
            "answer": max_tokens,
        },
        "retrieval_mode": "graphrag",
        "agentic": agentic,
        "retrieval_only": not answer_calls,
        "classifier_only": args.classifier_only,
        "response_cache": False,
        "learner": {
            "profile": LEARNER_PROFILE,
            "quick_check_reply": QUICK_CHECK_REPLY,
            "rule": RULE,
        },
        "replay": {
            "store": rel(REPLAY) if store else None,
            "mode": None if store is None else ("replay-only" if args.replay_only else "record"),
        },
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
    if previous is not None:
        # a resumed run keeps its configuration; record the code each session ran with
        manifest.setdefault("resumes", []).append({"git_sha": git_sha(), "at": now_iso()})
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    items_path, calls_path = raw / "items.jsonl", raw / "calls.jsonl"
    done_ids = {k for k, r in latest_items(read_jsonl(items_path)).items() if not r.get("error")}
    attempts = collections.Counter(str(r["item_id"]) for r in read_jsonl(items_path))
    todo = [i for i in items if i["id"] not in done_ids]
    print(f"run {run_id}: {len(items)} items, {len(todo)} to do, flags on: "
          f"{manifest['flags_on'] or 'none'} ({source})")  # fmt: skip
    throttle = Throttle(args.tpm, args.rpm)
    daily_waits: list[dict[str, Any]] = list(manifest.get("daily_waits") or [])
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
                retry = 0
                while retry < RETRIES:
                    retry += 1
                    await throttle.wait()
                    attempts[item["id"]] += 1
                    attempt = attempts[item["id"]]
                    turn = TurnInput(
                        question=item["question"],
                        history=history,
                        agentic=agentic,
                        use_cache=False,
                        max_tokens=max_tokens,
                        answer=answer_calls,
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
                    misses_before = getattr(embedder, "misses", 0)
                    outcome = None
                    try:
                        outcome = await run_item(pipeline, turn)
                    except LLMError as e:
                        error = str(e)[:500]
                    latency = int((time.monotonic() - t0) * 1000)
                    for k, call in enumerate(turn.calls):
                        rec = call_record(run_id, item, attempt, k, call, store)
                        out_calls.write(json.dumps(rec) + "\n")
                    out_calls.flush()
                    throttle.add(
                        sum(
                            c.tokens_in + c.tokens_out - c.cached_tokens
                            for c in turn.calls
                            if not c.replayed
                        ),
                        sum(1 for c in turn.calls if not c.replayed),
                    )
                    first = outcome.first if outcome is not None else None
                    final = outcome.final if outcome is not None else None
                    if outcome is not None and first is not None and final is not None:
                        t = first.trace
                        record.update(
                            latency_ms=latency,
                            model_latency_ms=sum(c.latency_ms for c in turn.calls),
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
                            diagnostic=outcome.quick_check,
                            turns=outcome.turns,
                            quick_check_reply=QUICK_CHECK_REPLY if outcome.turns == 2 else None,
                            final_contexts=[c.id for c in final.trace.chunks],
                            answered=final.answer is not None,
                            answer=final.content,
                            replayed_calls=sum(1 for c in turn.calls if c.replayed),
                            trace=t.model_dump(mode="json"),
                            final_trace=(
                                final.trace.model_dump(mode="json") if outcome.turns == 2 else None
                            ),
                        )
                        # A degraded turn (a fallback answered for a failed model call) is not the
                        # configuration being measured: the attempt counts as failed and is tried
                        # again (BUG-069). In --replay-only, a missing saved reply is such a case.
                        planner_down = any(s.reason == "planner unavailable" for s in t.controller)
                        if t.classifier_error:
                            error = f"classifier failed: {t.classifier_error}"
                        elif planner_down:
                            error = "controller failed: planner unavailable"
                        elif getattr(embedder, "misses", 0) > misses_before:
                            error = "replay-only: an embedding had no saved vector"
                        if error:
                            record["error"] = error
                            final = None
                    else:
                        record.update(latency_ms=latency, error=error or "no result")
                    out_items.write(json.dumps(record) + "\n")
                    out_items.flush()
                    if final is not None:
                        break
                    if error and any(m in error for m in DAILY_LIMIT_MARKERS):
                        wait = daily_wait_s(error) if args.wait_daily else None
                        if wait is None:
                            print(f"  daily limit reached at {item['id']}: stopping (resume later)")
                            status, stop = "partial: provider daily limit", True
                            break
                        # Wait as long as the provider says, then try the item again; calls that
                        # already succeeded are replayed, so a cut-off turn costs nothing twice.
                        # This wait does not use up one of the item's RETRIES.
                        daily_waits.append({"item_id": item["id"], "attempt": attempt,
                                            "wait_s": round(wait), "at": now_iso()})  # fmt: skip
                        print(f"  daily limit at {item['id']}: waiting {wait / 60:.0f} min")
                        await asyncio.sleep(wait)
                        retry -= 1
                        continue
                    if args.replay_only:  # nothing to wait for: the saved reply is missing
                        print(f"  {item['id']} failed ({error})")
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
    all_calls = read_jsonl(calls_path)
    summary = summarise_run(finals, all_calls)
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
        diagnostic_rate=summary["quality"]["diagnostic_rate"],
        daily_waits=daily_waits,
        replay={
            **manifest["replay"],
            **replay_log(all_calls),
            "embeddings_reused_last_session": getattr(embedder, "reused", None),
            "embeddings_new_last_session": getattr(embedder, "embedded", None),
        },
        reasoning_effort_reported=reported_effort(all_calls),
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
    p.add_argument(
        "--testset",
        help="test-set file (default: the current testset.jsonl); e.g. testset.v1.jsonl to "
        "compare with a run made before the F3 label changes",
    )
    p.add_argument("--baseline", action="store_true", help="every OPT flag off")
    p.add_argument("--opt", action="append", help="option=value, e.g. opt_prompt_trim=true")
    p.add_argument("--no-agentic", action="store_true")
    p.add_argument(
        "--retrieval-only",
        action="store_true",
        help="classifier, retrieval and controller only: no answer call (quality checks)",
    )
    p.add_argument(
        "--classifier-only",
        action="store_true",
        help="only the classifier is called (no controller, no answer)",
    )
    p.add_argument("--no-replay", action="store_true", help="never reuse saved replies")
    p.add_argument(
        "--wait-daily",
        action="store_true",
        help="on a provider daily limit, wait the time it names and continue instead of stopping",
    )
    p.add_argument(
        "--replay-only",
        action="store_true",
        help="offline: every call must have a saved reply; a missing one fails the item",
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
