"""Application settings, loaded from environment variables / .env."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Absolute so scripts work from any directory: apps/api/.env. COGNEXA_ENV_FILE points scripts at
# another file, e.g. the never-committed apps/api/.env.production used to seed production.
ENV_FILE = Path(os.environ.get("COGNEXA_ENV_FILE") or Path(__file__).resolve().parents[2] / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    # Comma-separated list in the environment, e.g. "http://localhost:3000,https://app.example.com"
    allowed_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    database_url: str | None = None
    # Tests only: when set, the test suite uses this database instead of database_url.
    test_database_url: str | None = None
    neo4j_uri: str | None = None
    neo4j_user: str | None = None
    neo4j_password: str | None = None

    health_check_timeout_s: float = 3.0

    default_subject_id: str = "dsa"

    # Embeddings: provider "fake" (deterministic, local) or a real provider wired in the LLM layer.
    # embedding_dim MUST equal the vector(N) column in supabase/migrations.
    embedding_provider: str = "fake"
    embedding_model: str = "fake-embedding"
    embedding_dim: int = 768

    # Auth (Supabase). Tokens are verified against the project's JWKS (ES256/RS256). The legacy
    # HS256 secret is accepted only when configured. Values equal to "REPLACE_ME" count as unset.
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    supabase_jwks_url: str | None = None
    supabase_jwt_secret: str | None = None
    jwt_audience: str = "authenticated"
    jwks_cache_ttl_s: int = 600
    profile_cache_ttl_s: float = 30.0

    # LLM providers (app/llm). Provider ids: fake | groq | gemini | ollama. Model ids come only
    # from env (admins can pick another configured model at runtime, app/llm/runtime.py).
    llm_primary_provider: str = "fake"
    llm_primary_model: str = "fake-model"
    llm_fallback_provider: str | None = "fake"
    llm_fallback_model: str | None = "fake-model"
    llm_judge_provider: str = "fake"
    llm_judge_model: str = "fake-model"
    groq_api_key: str | None = None
    gemini_api_key: str | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    # Empty = the google-genai SDK default; set "v1beta" if a model/feature needs the beta API.
    gemini_api_version: str | None = None
    # Thinking level for Gemini 3 models (minimal, low, medium, high); unset = the model default.
    # Evaluation configs set it per run (generator.thinking_level); production leaves it unset.
    gemini_thinking_level: str | None = None
    llm_timeout_s: float = 30.0
    llm_max_attempts: int = 3  # per provider, including the first try
    llm_backoff_base_s: float = 0.5
    llm_backoff_max_s: float = 8.0
    llm_breaker_threshold: int = 3  # consecutive failed calls before a provider is skipped
    llm_breaker_cooldown_s: float = 60.0

    # Local models through Ollama (app/llm/ollama.py).
    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str | None = None
    ollama_embed_model: str | None = None
    ollama_timeout_s: float = 600.0  # a cold model load can take minutes on a laptop
    ollama_num_ctx: int = 8192  # Ollama's own default (4096) truncates our prompts
    ollama_keep_alive: str = "30m"  # keep the model in memory between questions
    ollama_thinking_budget: int = 2048  # extra output tokens for models that always "think"
    # Task prefixes nomic-embed-text requires; set to empty for a model that needs none.
    ollama_embed_doc_prefix: str = "search_document: "
    ollama_embed_query_prefix: str = "search_query: "

    # Tutor pipeline (Phase 6).
    classify_threshold: float = 0.55  # below this the hybrid fallback also runs
    context_token_budget: int = 3000
    plain_rag_top_k: int = 6
    tutor_history_turns: int = 4

    # Token optimisation (Finish Mode F2, app/tutor/options.py). Each OPT_* flag is measured on
    # and off in evaluation/reports/*-token-optimisation/summary.md. Shortlist, skip and trim are
    # on by default, accepted PROVISIONALLY on qwen2.5:3b and offline (DEC-089); the Groq batch on
    # the frozen version confirms them or switches the riskiest off.
    token_estimator: str = "chars4"  # "chars4" | "calibrated" (app/llm/tokens.py)
    opt_catalogue_shortlist: bool = True
    shortlist_k: int = 12
    opt_skip_classifier_when_confident: bool = True
    # Tuned on the dev split for one embedding model (scripts/tune_skip_classifier.py); skipping
    # never happens with another embedding model. Model ids come only from env (CLAUDE.md §3), so
    # SKIP_CLASSIFIER_EMBEDDING_MODEL must name that model (.env.example) or the skip stays inert.
    skip_classifier_min_similarity: float = 0.71
    skip_classifier_min_margin: float = 0.02
    skip_classifier_embedding_model: str | None = None
    opt_intent_budget: bool = False
    intent_budgets: dict[str, int] = {}  # JSON, e.g. {"explain": 2000}; missing intents: defaults
    opt_history_compact: bool = False
    history_keep_turns: int = 2
    opt_prompt_trim: bool = True
    opt_prompt_cache_order: bool = False  # rejected on its pre-screen (F2 summary)
    opt_reasoning_effort: Literal["", "low", "medium", "high"] = ""

    # Mastery model (Phase 8, docs/ARCHITECTURE.md "Mastery model").
    mastery_learning_rate: float = 0.3
    mastery_weight_easy: float = 0.8  # difficulty 1
    mastery_weight_medium: float = 1.0  # difficulty 2
    mastery_weight_hard: float = 1.2  # difficulty 3
    mastery_prereq_penalty: float = 0.05  # wrong answer that diagnoses a weak prerequisite
    mastery_decay_base: float = 0.98  # effective = score * base ** (days / period)
    mastery_decay_period_days: float = 7.0
    mastery_weak_below: float = 0.4
    mastery_strong_above: float = 0.75

    # Quizzes (Phase 8).
    quiz_default_count: int = 8
    quiz_seconds_per_question: int = 60  # timed mode
    quiz_no_repeat_days: int = 7
    quiz_time_grace_s: int = 5

    # Feature flags (defaults; admins can override them in app_settings at runtime).
    agentic_mode: bool = True
    study_mode: bool = False

    @field_validator(
        "supabase_url",
        "supabase_service_role_key",
        "supabase_jwks_url",
        "supabase_jwt_secret",
        "database_url",
        "test_database_url",
        "groq_api_key",
        "gemini_api_key",
        "gemini_api_version",
        "gemini_thinking_level",
        "llm_fallback_provider",
        "llm_fallback_model",
        "ollama_chat_model",
        "ollama_embed_model",
        mode="after",
    )
    @classmethod
    def _placeholder_is_unset(cls, v: str | None) -> str | None:
        if v is None or not v.strip() or v.strip() == "REPLACE_ME":
            return None
        return v.strip()

    @property
    def jwt_issuer(self) -> str | None:
        return f"{self.supabase_url.rstrip('/')}/auth/v1" if self.supabase_url else None

    @property
    def effective_jwks_url(self) -> str | None:
        if self.supabase_jwks_url:
            return self.supabase_jwks_url
        return f"{self.jwt_issuer}/.well-known/jwks.json" if self.jwt_issuer else None

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str):
            v = [o.strip() for o in v.split(",") if o.strip()]
        # CORS runs with credentials, so a wildcard would let any site call the API as the user.
        if isinstance(v, list) and "*" in v:
            raise ValueError("ALLOWED_ORIGINS must list exact origins; '*' is not allowed")
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
