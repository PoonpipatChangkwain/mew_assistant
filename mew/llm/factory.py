"""LLM client factory — pick the brain backend from configuration.

Mew can route its main chat model through three providers, all behind the same
``chat`` / ``chat_stream`` interface:

* ``ollama``  — Ollama Cloud / local (default), via :class:`OllamaClient`
* ``gemini``  — Google AI Studio (``gemini-2.5-flash``), OpenAI-compatible
* ``alibaba`` — Alibaba Cloud Model Studio (Qwen), OpenAI-compatible

The picker (or ``MEW_PROVIDER`` in .env) sets ``config.provider``; this factory
turns that into the right client so the rest of the harness stays provider-blind.
"""

from __future__ import annotations

from ..config import Config
from .ollama_client import OllamaClient
from .openai_client import OpenAICompatibleClient


def build_client(config: Config):
    """Return the chat client for the configured provider."""
    provider = (config.provider or "ollama").strip().lower()

    if provider == "gemini":
        return OpenAICompatibleClient(
            api_key=config.gemini_api_key,
            model=config.gemini_model,
            base_url=config.gemini_base_url,
            provider="gemini",
        )
    if provider == "alibaba":
        return OpenAICompatibleClient(
            api_key=config.alibaba_api_key,
            model=config.alibaba_model,
            base_url=config.alibaba_base_url,
            provider="alibaba",
        )
    return OllamaClient(api_key=config.api_key, model=config.model, host=config.host)
