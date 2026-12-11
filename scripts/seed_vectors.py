"""Embed content_chunks into one embedding model's vector space.

Each model has its own space, so embedding with a second model keeps the first one's vectors.
Batched, retrying and resumable: only chunks whose vector is missing or was computed from older
text are embedded (tracked by content hash), so re-running is cheap and safe. Refuses to run when
the provider, EMBEDDING_DIM, the code and the database column disagree about the vector size.
Refuses a non-local database without --allow-remote.

Usage: uv run --project apps/api python scripts/seed_vectors.py
           [--embedding-provider fake|gemini|ollama] [--embedding-model ID]
           [--limit N] [--allow-remote]
Without --embedding-provider the EMBEDDING_* variables decide.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from urllib.parse import urlparse

from app.content.vectors import (
    DimensionMismatchError,
    check_dimensions,
    embed_pending,
    vector_spaces,
)
from app.core.config import Settings
from app.db.engine import engine_from_settings, session_factory
from app.llm.embeddings import (
    EMBEDDING_PROVIDER_IDS,
    EmbeddingProviderUnavailableError,
    get_embedding_provider,
)
from app.llm.errors import LLMError
from app.llm.selection import Choice, current_choices, with_choices

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "postgres"}


async def run(args: argparse.Namespace) -> int:
    settings = Settings()
    url = settings.database_url or ""
    host = urlparse(url.replace("postgresql+asyncpg://", "postgresql://")).hostname or ""
    if not url or "REPLACE_ME" in url:
        print("ERROR: DATABASE_URL is not set.")
        return 2
    if host not in LOCAL_HOSTS and not args.allow_remote:
        print(f"Refusing to embed into non-local host '{host}' without --allow-remote.")
        return 2
    try:
        if args.embedding_provider or args.embedding_model:
            name = args.embedding_provider or current_choices(settings)["embedding"].provider
            choice = Choice(name, args.embedding_model or "")
            settings = with_choices(settings, {"embedding": choice})
        provider = get_embedding_provider(settings)
    except (EmbeddingProviderUnavailableError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 2

    engine = engine_from_settings(settings)
    try:
        async with session_factory(engine)() as session:
            try:
                await check_dimensions(session, provider, settings.embedding_dim)
            except DimensionMismatchError as exc:
                print(f"ERROR: {exc}")
                return 2
            try:
                result = await embed_pending(session, provider, limit=args.limit)
            except (LLMError, DimensionMismatchError) as exc:
                print(f"ERROR: embedding with '{provider.model}' failed: {exc}")
                return 1
            spaces = await vector_spaces(session)
    finally:
        await provider.aclose()
        await engine.dispose()
    print(
        f"Embedded {result.embedded} chunk(s) in {result.batches} batch(es) with "
        f"'{provider.model}' (dim {provider.dim}); {result.skipped_unchanged} unchanged/skipped"
    )
    for space in spaces:
        print(f"  vector space {space.model}: {space.current}/{space.total} chunks current")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embedding-provider", choices=EMBEDDING_PROVIDER_IDS)
    parser.add_argument("--embedding-model", help="model id (default: from the environment)")
    parser.add_argument("--limit", type=int, default=None, help="embed at most N chunks")
    parser.add_argument("--allow-remote", action="store_true")
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
