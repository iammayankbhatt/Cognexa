"""Seed the demo accounts and history used by the demo video (LOCAL stack only).

    uv run --project apps/api python demo/seed_demo.py            # create or refresh (idempotent)
    uv run --project apps/api python demo/seed_demo.py --reset    # delete the demo data, then seed

Creates:
- a student "Riya Sharma" <riya.demo@example.com> and an admin <admin.demo@example.com>,
  auto-confirmed, onboarding done;
- the student's quiz history, taken through the real API so mastery, spaced review and the
  recommender are computed by the product itself: strong in the foundations, weak in Function
  Calls & the Call Stack, Recursion and Tree Traversals, so the recommender points at call_stack;
  timestamps are then spread over the last ten days;
- one reported tutor answer (moderation queue) and one pending LLM edge proposal (review queue).

The demo password is generated at run time and kept in memory. make_video.py passes it in through
the DEMO_PASSWORD environment variable; it is never printed or written to disk.
Refuses to run unless the database, Supabase and the API are all on localhost.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.core.config import get_settings  # noqa: E402

STUDENT = {"email": "riya.demo@example.com", "name": "Riya Sharma", "role": "student"}
ADMIN = {"email": "admin.demo@example.com", "name": "Demo Admin", "role": "admin"}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
QUESTIONS = ROOT / "data" / "subjects" / "dsa" / "questions"

# (concept, number of questions, indexes answered wrong, days ago). Order = order taken.
# Strong foundations first (oldest), then the weak chain, Tree Traversals the most recent failure.
STRONG = [
    "variables_memory", "control_flow", "functions", "arrays", "discrete_math_basics",
    "pointers_references", "stack_heap_memory", "strings", "singly_linked_list", "stack",
    "tree_basics", "binary_tree",
]  # fmt: skip
HISTORY: list[tuple[str, int, set[int], float]] = [
    # first round: mostly right (days 10 to 7.25 ago)
    *[(c, 6, {5} if i % 4 == 3 else set(), 10.0 - 0.25 * i) for i, c in enumerate(STRONG)],
    # second round a few days later: all right, so the foundations end up strong
    *[(c, 6, set(), 6.5 - 0.25 * i) for i, c in enumerate(STRONG)],
    ("call_stack", 6, {1, 2, 4, 5}, 3.0),
    ("recursion", 3, {0, 2}, 2.0),  # 3 questions only: the video's recursion quiz needs fresh ones
    ("dfs_tree_traversals", 6, {0, 2, 3, 5}, 1.0),
]
REPORTED_QUESTION = "What is the difference between a stack and a queue?"
REPORT_COMMENT = "The answer does not say when to pick a deque instead of either one."
PROPOSAL = {
    "subject_id": "dsa",
    "source": "call_stack",
    "target": "dfs",
    "edge_type": "PREREQUISITE_OF",
}
PROPOSAL_RATIONALE = (
    "The DFS notes explain recursion-depth crashes on large graphs and the iterative fix with an "
    "explicit stack in terms of stack frames, which is taught in Function Calls & the Call Stack."
)


class Refused(SystemExit):
    pass


def _host(url: str | None) -> str | None:
    if not url:
        return None
    return urlparse(url.replace("+asyncpg", "")).hostname


def check_local(api_url: str) -> None:
    s = get_settings()
    problems = []
    if s.app_env == "production":
        problems.append("APP_ENV is production")
    for label, url in (
        ("DATABASE_URL", s.database_url),
        ("SUPABASE_URL", s.supabase_url),
        ("API URL", api_url),
    ):
        if _host(url) not in LOCAL_HOSTS:
            problems.append(f"{label} is not on localhost")
    if not s.supabase_service_role_key:
        problems.append("SUPABASE_SERVICE_ROLE_KEY is not set")
    if problems:
        raise Refused(
            "seed_demo.py refuses to run: " + "; ".join(problems) + " (local stack only)."
        )


# ------------------------------------------------------------------ answer keys from the content
def load_keys() -> dict[str, dict[str, Any]]:
    keys: dict[str, dict[str, Any]] = {}
    for f in QUESTIONS.glob("*.yaml"):
        if f.name.startswith("_"):
            continue
        data = yaml.safe_load(f.read_text(encoding="utf-8"))
        for q in data.get("questions", []):
            keys[q["id"]] = q
    return keys


def response_for(q: dict[str, Any], correct: bool) -> Any:
    t, ans = q["type"], q.get("answer")
    if correct:
        return ans
    if t == "mcq":
        return next(o["id"] for o in q["options"] if o["id"] != ans)
    if t == "multi_select":
        return [next(o["id"] for o in q["options"] if o["id"] not in ans)]
    if t == "true_false":
        return not ans
    if t == "code_output":
        return "error"
    return "I am not sure."


# ------------------------------------------------------------------ Supabase admin + API helpers
class Stack:
    def __init__(self, api_url: str) -> None:
        s = get_settings()
        self.supabase = str(s.supabase_url).rstrip("/")
        key = str(s.supabase_service_role_key)
        self.admin_headers = {"apikey": key, "Authorization": f"Bearer {key}"}
        self.api = api_url.rstrip("/")
        self.http = httpx.Client(timeout=60)

    def find_user(self, email: str) -> str | None:
        page = 1
        while True:
            r = self.http.get(
                f"{self.supabase}/auth/v1/admin/users",
                params={"page": page, "per_page": 200},
                headers=self.admin_headers,
            )
            r.raise_for_status()
            users = r.json().get("users", [])
            for u in users:
                if (u.get("email") or "").lower() == email:
                    return str(u["id"])
            if len(users) < 200:
                return None
            page += 1

    def delete_user(self, uid: str) -> None:
        r = self.http.delete(
            f"{self.supabase}/auth/v1/admin/users/{uid}", headers=self.admin_headers
        )
        if r.status_code not in (200, 204, 404):
            r.raise_for_status()

    def upsert_user(self, who: dict[str, str], password: str) -> tuple[str, bool]:
        """Returns (user id, created)."""
        uid = self.find_user(who["email"])
        body = {
            "password": password,
            "email_confirm": True,
            "user_metadata": {"full_name": who["name"]},
        }
        if uid:
            r = self.http.put(
                f"{self.supabase}/auth/v1/admin/users/{uid}", json=body, headers=self.admin_headers
            )
            r.raise_for_status()
            return uid, False
        r = self.http.post(
            f"{self.supabase}/auth/v1/admin/users",
            json={"email": who["email"], **body},
            headers=self.admin_headers,
        )
        r.raise_for_status()
        return str(r.json()["id"]), True

    def set_profile(self, uid: str, fields: dict[str, Any]) -> None:
        r = self.http.patch(
            f"{self.supabase}/rest/v1/profiles",
            params={"id": f"eq.{uid}"},
            json=fields,
            headers={**self.admin_headers, "Prefer": "return=minimal"},
        )
        r.raise_for_status()

    def token(self, email: str, password: str) -> str:
        r = self.http.post(
            f"{self.supabase}/auth/v1/token",
            params={"grant_type": "password"},
            json={"email": email, "password": password},
            headers={"apikey": self.admin_headers["apikey"]},
        )
        r.raise_for_status()
        return str(r.json()["access_token"])

    def call(self, token: str, method: str, path: str, **kw: Any) -> Any:
        for attempt in range(6):
            r = self.http.request(
                method, f"{self.api}{path}", headers={"Authorization": f"Bearer {token}"}, **kw
            )
            if r.status_code == 429:  # per-route rate limit: wait and retry
                asyncio.run(asyncio.sleep(min(30, 5 * (attempt + 1))))
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
            return r.json() if r.content else None
        raise RuntimeError(f"{method} {path}: still rate limited")

    def ask(self, token: str, question: str) -> str:
        """Ask the tutor through the SSE endpoint; returns the assistant message id."""
        thread = self.call(token, "POST", "/tutor/threads", json={"subject_id": "dsa"})
        url = f"{self.api}/tutor/threads/{thread['id']}/messages"
        event, message_id = None, None
        with self.http.stream(
            "POST",
            url,
            json={"content": question, "mode": "graphrag"},
            headers={"Authorization": f"Bearer {token}", "Accept": "text/event-stream"},
        ) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:") and event in ("done", "error"):
                    data = json.loads(line[5:])
                    if event == "error":
                        raise RuntimeError(f"tutor error: {data.get('code')}")
                    message_id = data["message_id"]
        if not message_id:
            raise RuntimeError("tutor stream ended without a message id")
        return str(message_id)


# ------------------------------------------------------------------ database (local only)
async def db_exec(statements: list[tuple[str, dict[str, Any]]]) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(str(get_settings().database_url))
    try:
        async with engine.begin() as conn:
            for sql, params in statements:
                await conn.execute(text(sql), params)
    finally:
        await engine.dispose()


def remove_proposal() -> list[tuple[str, dict[str, Any]]]:
    return [
        (
            "delete from graph_proposals where type = 'add_edge' and proposed_by = 'llm' "
            "and payload->>'source' = :s and payload->>'target' = :t",
            {"s": PROPOSAL["source"], "t": PROPOSAL["target"]},
        )
    ]


def backdate(uid: str, session_days: dict[str, float]) -> list[tuple[str, dict[str, Any]]]:
    """Spread the history over the last days: each session (and its answers, mastery and review
    dates) moves back by its offset."""
    out: list[tuple[str, dict[str, Any]]] = []
    for sid, days in session_days.items():
        p = {"sid": sid, "uid": uid, "d": dt.timedelta(days=days)}
        out.append(
            (
                "update quiz_sessions set started_at = started_at - cast(:d as interval), "
                "submitted_at = submitted_at - cast(:d as interval), "
                "created_at = created_at - cast(:d as interval) where id = cast(:sid as uuid) and user_id = cast(:uid as uuid)",
                p,
            )
        )
        out.append(
            (
                "update quiz_answers set created_at = created_at - cast(:d as interval) "
                "where session_id = cast(:sid as uuid) and user_id = cast(:uid as uuid)",
                p,
            )
        )
    out.append(
        (
            "update mastery m set last_practiced_at = x.last, "
            "next_review_at = x.last + make_interval(days => greatest(m.review_interval_days, 1)) "
            "from (select q.concept_id, max(a.created_at) as last from quiz_answers a "
            "join questions q on q.id = a.question_id where a.user_id = cast(:uid as uuid) group by q.concept_id) x "
            "where m.user_id = cast(:uid as uuid) and m.concept_id = x.concept_id",
            {"uid": uid},
        )
    )
    return out


# ------------------------------------------------------------------ main
def seed(reset: bool, api_url: str) -> None:
    check_local(api_url)
    stack = Stack(api_url)
    if reset:
        for who in (STUDENT, ADMIN):
            uid = stack.find_user(who["email"])
            if uid:
                stack.delete_user(uid)  # cascades to profile, quizzes, mastery, chat, reports
        asyncio.run(db_exec(remove_proposal()))
        print("demo data removed")

    password = os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(18)
    student_id, created = stack.upsert_user(STUDENT, password)
    admin_id, _ = stack.upsert_user(ADMIN, password)
    stack.set_profile(student_id, {"display_name": STUDENT["name"], "role": "student",
                                   "onboarding_completed": True, "experience_level": "beginner",
                                   "theme": "neon-noir"})  # fmt: skip
    stack.set_profile(admin_id, {"display_name": ADMIN["name"], "role": "admin",
                                 "onboarding_completed": True, "theme": "neon-noir"})  # fmt: skip
    print("demo accounts ready (student, admin)")

    token = stack.token(STUDENT["email"], password)
    history = stack.call(token, "GET", "/quiz/history")
    items = history.get("items", history) if isinstance(history, dict) else history
    if items and not created:
        print("student history already present (use --reset to rebuild it)")
    else:
        # A reported answer first, before any mastery exists (so no quick check is asked).
        message_id = stack.ask(token, REPORTED_QUESTION)
        stack.call(token, "POST", f"/tutor/messages/{message_id}/feedback",
                   json={"rating": -1, "report": {"reason": "incomplete", "comment": REPORT_COMMENT}})  # fmt: skip
        print("reported answer added to the moderation queue")

        keys = load_keys()
        session_days: dict[str, float] = {}
        for concept, count, wrong, days in HISTORY:
            sess = stack.call(token, "POST", "/quiz/sessions",
                              json={"mode": "concept", "concept_id": concept, "count": max(3, count)})  # fmt: skip
            questions = (
                sess["questions"][:count] if count < len(sess["questions"]) else sess["questions"]
            )
            for i, q in enumerate(questions):
                stack.call(token, "POST", f"/quiz/sessions/{sess['id']}/answers",
                           json={"question_id": q["id"], "time_ms": 25_000 + 4_000 * i,
                                 "response": response_for(keys[q["id"]], i not in wrong)})  # fmt: skip
            stack.call(token, "POST", f"/quiz/sessions/{sess['id']}/submit", json={"responses": {}})
            session_days[str(sess["id"])] = days
            print(
                f"  quiz {concept}: {len(questions) - len(wrong & set(range(len(questions))))}/{len(questions)}"
            )
        asyncio.run(db_exec(backdate(student_id, session_days)))
        print("quiz history spread over the last 10 days")

    asyncio.run(db_exec(remove_proposal() + [(
        "insert into graph_proposals (type, payload, rationale, confidence, status, proposed_by) "
        "values ('add_edge', cast(:p as jsonb), :r, 0.86, 'pending', 'llm')",
        {"p": json.dumps(PROPOSAL), "r": PROPOSAL_RATIONALE},
    )]))  # fmt: skip
    print("pending LLM edge proposal added (call_stack -> dfs)")

    # Cached answers about the demo concepts would replay instantly (and skip the quick check), so
    # the video shows a freshly generated turn. Local cache entries only.
    asyncio.run(db_exec([(
        "update response_cache set invalidated = true where key_hash like 'resp:%' "
        "and concept_ids && array['recursion', 'call_stack', 'functions']::text[]",
        {},
    )]))  # fmt: skip
    print("local cached answers for the demo concepts invalidated")


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--reset", action="store_true", help="delete the demo accounts and data first")
    ap.add_argument("--api", default=os.environ.get("DEMO_API_URL", "http://localhost:8000"))
    args = ap.parse_args()
    seed(args.reset, args.api)


if __name__ == "__main__":
    main()
