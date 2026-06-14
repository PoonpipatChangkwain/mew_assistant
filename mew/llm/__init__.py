"""LLM backbone — Ollama Cloud + OpenAI-compatible (Gemini, Alibaba) clients."""

from .factory import build_client
from .ollama_client import OllamaClient, LLMError, ChatMessage
from .openai_client import OpenAICompatibleClient

__all__ = ["OllamaClient", "OpenAICompatibleClient", "build_client", "LLMError", "ChatMessage"]
