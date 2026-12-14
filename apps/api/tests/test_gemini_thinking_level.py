"""Gemini thinking level is a provider parameter, unset by default (evaluation harness only)."""

from app.llm.gemini import GeminiProvider
from app.llm.types import CallOptions


def test_default_sends_no_thinking_config() -> None:
    config = GeminiProvider("m", "k")._config(None, CallOptions())
    assert config.thinking_config is None


def test_minimal_level_is_sent() -> None:
    config = GeminiProvider("m", "k", thinking_level="minimal")._config(None, CallOptions())
    assert config.thinking_config is not None
    assert str(config.thinking_config.thinking_level).endswith("MINIMAL")
