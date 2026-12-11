"""The admin's runtime provider toggle (/admin/ai-providers), against a throwaway Postgres.
Provider probing and the embedding check are stubbed: no network, no models."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import pytest

from app.api.admin_providers import get_embedding_check, get_prober
from app.core.config import Settings
from app.llm.catalog import ProviderStatus
from app.llm.errors import FatalLLMError
from tests.conftest import requires_postgres
from tests.test_auth_api import Env, env  # noqa: F401

pytestmark = requires_postgres

URL = "/admin/ai-providers"


def providers() -> list[ProviderStatus]:
    return [
        ProviderStatus(
            "ollama",
            "Ollama (local)",
            local=True,
            chat_models=["local-chat"],
            embedding_models=["local-embed"],
        ),
        ProviderStatus(
            "groq", "Groq", configured=False, reachable=False, reason="GROQ_API_KEY is not set."
        ),
        ProviderStatus(
            "fake",
            "Offline fake (testing)",
            chat_models=["fake-model"],
            embedding_models=["fake-embedding"],
        ),
    ]


@dataclass
class PEnv:
    env: Env
    app: Any
    embedding_error: Exception | None = None
    checked: list[Settings] = field(default_factory=list)

    async def admin(self) -> dict[str, str]:
        _, headers = await self.env.user("boss@example.com", role="admin")
        return headers

    async def stored(self) -> dict[str, Any]:
        value = await self.env.db.fetchval(
            "select value from app_settings where key = 'ai.providers'"
        )
        return json.loads(value) if value else {}


@pytest.fixture
async def penv(env: Env) -> AsyncIterator[PEnv]:  # noqa: F811
    app = env.client._transport.app  # type: ignore[attr-defined]
    p = PEnv(env, app)

    async def probe(_: Settings) -> list[ProviderStatus]:
        return providers()

    async def check(chosen: Settings) -> None:
        p.checked.append(chosen)
        if p.embedding_error:
            raise p.embedding_error

    app.dependency_overrides[get_prober] = lambda: probe
    app.dependency_overrides[get_embedding_check] = lambda: check
    yield p


def role(body: dict[str, Any], name: str) -> dict[str, Any]:
    return next(r for r in body["roles"] if r["role"] == name)


async def test_only_admins_can_see_or_change_providers(penv: PEnv) -> None:
    for email, kind in (("s@example.com", "student"), ("r@example.com", "reviewer")):
        _, headers = await penv.env.user(email, role=kind)
        assert (await penv.env.client.get(URL, headers=headers)).status_code == 403
        r = await penv.env.client.put(
            URL, headers=headers, json={"chat_primary": {"provider": "ollama", "model": "x"}}
        )
        assert r.status_code == 403
    assert (await penv.env.client.get(URL)).status_code == 401
    assert await penv.stored() == {}


async def test_defaults_come_from_the_environment(penv: PEnv) -> None:
    r = await penv.env.client.get(URL, headers=await penv.admin())
    assert r.status_code == 200, r.text
    body = r.json()
    assert [x["role"] for x in body["roles"]] == [
        "chat_primary",
        "chat_fallback",
        "judge",
        "embedding",
    ]
    assert {x["source"] for x in body["roles"]} == {"env"}
    assert role(body, "chat_primary")["provider"] == "fake"
    assert role(body, "chat_fallback")["provider"] == "fake"
    groq = next(p for p in body["providers"] if p["id"] == "groq")
    assert groq["reason"] == "GROQ_API_KEY is not set."
    assert body["embedding_dim"] == 768 and body["vector_spaces"] == []


async def test_a_change_takes_effect_is_audited_and_can_be_undone(penv: PEnv) -> None:
    client, headers = penv.env.client, await penv.admin()
    _, student = await penv.env.user("s@example.com")
    before = (await client.get("/tutor/model", headers=student)).json()
    assert before == {"provider": "fake", "model": "fake-model", "local": False}

    r = await client.put(
        URL, headers=headers, json={"chat_primary": {"provider": "ollama", "model": "local-chat"}}
    )
    assert r.status_code == 200, r.text
    primary = role(r.json(), "chat_primary")
    assert (primary["provider"], primary["model"], primary["source"]) == (
        "ollama",
        "local-chat",
        "admin",
    )
    assert primary["default_provider"] == "fake"
    assert role(r.json(), "judge")["source"] == "env"
    assert penv.app.state.llm.signature == "ollama:local-chat"
    assert penv.app.state.tutor.llm is penv.app.state.llm
    after = (await client.get("/tutor/model", headers=student)).json()
    assert after == {"provider": "ollama", "model": "local-chat", "local": True}

    entry = await penv.env.db.fetchrow(
        "select action, target, details from audit_log order by created_at desc limit 1"
    )
    assert (entry["action"], entry["target"]) == ("ai_providers.update", "chat_primary")
    assert json.loads(entry["details"])["chat_primary"]["provider"] == "ollama"

    r = await client.put(URL, headers=headers, json={"chat_primary": None})
    assert r.status_code == 200, r.text
    assert role(r.json(), "chat_primary")["source"] == "env"
    assert penv.app.state.llm.signature == "fake:fake-model"
    assert await penv.stored() == {}


async def test_a_change_saved_by_another_process_applies_on_the_next_request(penv: PEnv) -> None:
    _, student = await penv.env.user("s@example.com")
    await penv.env.client.get("/tutor/model", headers=student)
    await penv.env.db.execute(
        "insert into app_settings (key, value) values ('ai.providers', $1::jsonb)",
        json.dumps({"chat_primary": {"provider": "ollama", "model": "local-chat"}}),
    )
    r = await penv.env.client.get("/tutor/model", headers=student)
    assert r.json()["provider"] == "ollama"


async def test_each_role_is_changed_on_its_own(penv: PEnv) -> None:
    client, headers = penv.env.client, await penv.admin()
    state = penv.app.state
    chat, embedder = state.llm, state.tutor.embedder
    r = await client.put(
        URL, headers=headers, json={"judge": {"provider": "ollama", "model": "local-chat"}}
    )
    assert r.status_code == 200, r.text
    assert state.judge_llm.signature == "ollama:local-chat"
    assert state.llm is chat and state.tutor.embedder is embedder

    r = await client.put(
        URL, headers=headers, json={"embedding": {"provider": "ollama", "model": "local-embed"}}
    )
    assert r.status_code == 200, r.text
    assert (state.tutor.embedder.name, state.tutor.embedder.model) == ("ollama", "local-embed")
    assert [s.embedding_model for s in penv.checked] == ["local-embed"]
    assert set(await penv.stored()) == {"judge", "embedding"}


async def test_the_fallback_can_be_switched_off(penv: PEnv) -> None:
    client, headers = penv.env.client, await penv.admin()
    r = await client.put(
        URL, headers=headers, json={"chat_primary": {"provider": "ollama", "model": "local-chat"}}
    )
    assert r.status_code == 200, r.text
    assert [x.name for x in penv.app.state.llm.providers] == ["ollama", "fake"]
    r = await client.put(URL, headers=headers, json={"chat_fallback": {"provider": "none"}})
    assert r.status_code == 200, r.text
    assert role(r.json(), "chat_fallback")["provider"] == "none"
    assert [x.name for x in penv.app.state.llm.providers] == ["ollama"]


@pytest.mark.parametrize(
    ("body", "code", "text"),
    [
        ({"chat_primary": {"provider": "groq", "model": "x"}}, "provider_unavailable", "GROQ_API"),
        ({"chat_primary": {"provider": "ollama", "model": "nope"}}, "validation_error", "nope"),
        ({"embedding": {"provider": "ollama", "model": "local-chat"}}, "validation_error", "embed"),
        ({"chat_primary": {"provider": "acme", "model": "x"}}, "validation_error", "Unknown"),
        ({"chat_primary": {"provider": "none"}}, "validation_error", "fallback"),
        ({}, "validation_error", "at least one"),
        ({"student": {"provider": "fake"}}, "validation_error", ""),
    ],
)
async def test_unusable_choices_are_refused(
    penv: PEnv, body: dict[str, Any], code: str, text: str
) -> None:
    r = await penv.env.client.put(URL, headers=await penv.admin(), json=body)
    assert r.status_code == 422, r.text
    error = r.json()["error"]
    assert error["code"] == code and text in error["message"]
    assert await penv.stored() == {}


async def test_an_embedding_model_that_fails_the_dimension_check_is_not_saved(penv: PEnv) -> None:
    penv.embedding_error = FatalLLMError("model returned 1024 dimensions, expected 768")
    r = await penv.env.client.put(
        URL,
        headers=await penv.admin(),
        json={"embedding": {"provider": "ollama", "model": "local-embed"}},
    )
    assert r.status_code == 422
    assert "1024 dimensions" in r.json()["error"]["message"]
    assert await penv.stored() == {}
    assert penv.app.state.tutor.embedder.name == "fake"
