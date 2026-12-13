"""Rehearse the whole user-study flow on the LOCAL stack with clearly marked test accounts.

    uv run --project apps/api python scripts/study_dry_run.py [--accounts 4]

Needs the local API on :8000, local Supabase and Postgres (docs/study/DRY_RUN.md). It refuses any
non-local URL. Test accounts are `dryrun-NN@cognexa-test.invalid` with the name `TEST-DATA NN`;
they are deleted at the end and the study switch is restored. Nothing here is a result: it only
shows that consent, assignment, test gating, withdrawal and the anonymised export work. The
anonymised CSV is written to the folder given by --out (default: the system temp folder), never
into evaluation/study/.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import asyncpg
import httpx
from app.core.config import Settings
from app.db.engine import to_asyncpg_dsn

LOCAL = {"localhost", "127.0.0.1", "::1"}
FORBIDDEN = ("@", "email", "name")  # CSV header fragments that must not appear


def local_only(url: str) -> None:
    if (urlparse(url).hostname or "") not in LOCAL:
        raise SystemExit(
            f"Refusing a non-local URL ({url}): the dry run is local only."
        )


def anon_key() -> str:
    for line in Path("apps/web/.env.local").read_text(encoding="utf-8").splitlines():
        if line.startswith("NEXT_PUBLIC_SUPABASE_ANON_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("NEXT_PUBLIC_SUPABASE_ANON_KEY not found in apps/web/.env.local")


async def main_async(args: argparse.Namespace) -> int:
    st = Settings()
    sb = (st.supabase_url or "").rstrip("/")
    for u in (sb, args.api, st.database_url or ""):
        local_only(u.replace("postgresql+asyncpg", "postgresql"))
    service = st.supabase_service_role_key or ""
    log: list[str] = []
    ok = True

    def check(label: str, cond: bool, detail: str = "") -> None:
        nonlocal ok
        ok &= bool(cond)
        log.append(
            f"{'PASS' if cond else 'FAIL'}  {label}"
            + (f"  ({detail})" if detail else "")
        )

    db = await asyncpg.connect(
        to_asyncpg_dsn(st.database_url or ""), statement_cache_size=0
    )
    admin_h = {"apikey": service, "Authorization": f"Bearer {service}"}
    created: list[str] = []
    prior = await db.fetchrow(
        "select enabled, assignment from study_settings where id = 1"
    )
    async with httpx.AsyncClient(timeout=60) as http:

        async def make_user(n: int, role: str = "student") -> dict[str, str]:
            email = f"dryrun-{n:02d}@cognexa-test.invalid"
            pw = f"Dry-run-{os.urandom(6).hex()}"
            r = await http.post(
                f"{sb}/auth/v1/admin/users",
                headers=admin_h,
                json={
                    "email": email,
                    "password": pw,
                    "email_confirm": True,
                    "user_metadata": {"full_name": f"TEST-DATA {n:02d}"},
                },
            )
            r.raise_for_status()
            uid = r.json()["id"]
            created.append(uid)
            if role != "student":
                await db.execute(
                    "update profiles set role = $1::user_role where id = $2::uuid",
                    role,
                    uid,
                )
            t = await http.post(
                f"{sb}/auth/v1/token?grant_type=password",
                headers={"apikey": anon_key()},
                json={"email": email, "password": pw},
            )
            t.raise_for_status()
            return {"Authorization": f"Bearer {t.json()['access_token']}", "x": uid}

        async def api(
            method: str, path: str, h: dict[str, str], **kw: Any
        ) -> httpx.Response:
            hh = {k: v for k, v in h.items() if k != "x"}
            return await http.request(method, f"{args.api}{path}", headers=hh, **kw)

        try:
            admin = await make_user(0, role="admin")
            await asyncio.sleep(1)
            r = await api(
                "PUT",
                "/admin/study",
                admin,
                json={
                    "enabled": True,
                    "assignment": "random",
                    "posttest_unlock_at": "2020-01-01T00:00:00Z",
                },
            )
            check("admin switched the study on", r.status_code == 200, r.text[:80])
            users = [await make_user(i) for i in range(1, args.accounts + 1)]
            groups: dict[str, int] = {}
            for i, u in enumerate(users, 1):
                state = (await api("GET", "/study/me", u)).json()
                check(
                    f"user {i}: sees the consent step",
                    state.get("step") == "consent",
                    str(state.get("step")),
                )
                r = await api("POST", "/quiz/sessions", u, json={"mode": "pretest"})
                check(
                    f"user {i}: pre-test blocked before consent", r.status_code == 409
                )
                state = (await api("POST", "/study/consent", u)).json()
                g = state.get("group", "?")
                groups[g] = groups.get(g, 0) + 1
                check(
                    f"user {i}: consent gives group + pre-test step",
                    g in ("adaptive", "baseline") and state["step"] == "pretest",
                    f"{g}/{state.get('step')}",
                )
                pre = (
                    await api("POST", "/quiz/sessions", u, json={"mode": "pretest"})
                ).json()
                check(
                    f"user {i}: pre-test has 20 questions",
                    len(pre.get("questions", [])) == 20,
                )
                await submit(api, db, u, pre, correct=6 + i)
                state = (await api("GET", "/study/me", u)).json()
                check(
                    f"user {i}: pre-test scored, learning step",
                    state["step"] == "learning" and state["pretest"]["score"] == 6 + i,
                    str(state["pretest"]["score"]),
                )
                post = (
                    await api("POST", "/quiz/sessions", u, json={"mode": "posttest"})
                ).json()
                check(
                    f"user {i}: post-test has 20 questions",
                    len(post.get("questions", [])) == 20,
                )
                pre_ids = {q["id"] for q in pre["questions"]}
                check(
                    f"user {i}: post-test shares no item with the pre-test",
                    not pre_ids & {q["id"] for q in post["questions"]},
                )
                await submit(api, db, u, post, correct=10 + i)
                state = (await api("GET", "/study/me", u)).json()
                check(
                    f"user {i}: complete",
                    state["step"] == "complete",
                    str(state["step"]),
                )
            check(
                "groups balanced",
                abs(groups.get("adaptive", 0) - groups.get("baseline", 0)) <= 1,
                str(groups),
            )

            w = await api("POST", "/study/withdraw", users[-1])
            check("last user withdrew", w.status_code in (200, 204), str(w.status_code))
            ex = await api("GET", "/admin/study/export.csv", admin)
            check("export works", ex.status_code == 200)
            rows = list(csv.DictReader(io.StringIO(ex.text)))
            header = ",".join(rows[0].keys()) if rows else ""
            check(
                "export lists the participants who did not withdraw",
                len(rows) == args.accounts - 1,
                f"{len(rows)} rows",
            )
            check(
                "export has no e-mail or name",
                "cognexa-test" not in ex.text
                and not any(f in header.lower() for f in ("email", "name")),
            )
            out = Path(args.out or tempfile.gettempdir()) / "cognexa-study-DRYRUN.csv"
            out.write_text(ex.text, encoding="utf-8")
            log.append(f"export written to {out} (test data; not for analysis)")
        finally:
            await db.execute(
                "update study_settings set enabled = $1, assignment = $2, posttest_unlock_at = null where id = 1",
                prior["enabled"],
                prior["assignment"],
            )
            for uid in created:
                await http.delete(f"{sb}/auth/v1/admin/users/{uid}", headers=admin_h)
            left = await db.fetchval(
                "select count(*) from auth.users where email like '%@cognexa-test.invalid'"
            )
            check("test accounts deleted", left == 0, f"{left} left")
            await db.close()
    print("\n".join(log))
    return 0 if ok else 1


async def submit(
    api: Any,
    db: asyncpg.Connection,
    h: dict[str, str],
    session: dict[str, Any],
    correct: int,
) -> None:
    responses: dict[str, Any] = {}
    for i, q in enumerate(session["questions"]):
        if i < correct:
            responses[q["id"]] = json.loads(
                await db.fetchval("select answer from questions where id = $1", q["id"])
            )
    r = await api(
        "POST",
        f"/quiz/sessions/{session['id']}/submit",
        h,
        json={"responses": responses},
    )
    r.raise_for_status()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--accounts", type=int, default=4)
    p.add_argument("--out", default=None)
    return asyncio.run(main_async(p.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
