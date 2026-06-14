"""Configuration for Mew, loaded from environment / .env file.

No secrets are hardcoded (SECURITY-12). The Ollama Cloud API key is read from
the environment only. Call :func:`load_config` once at startup.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - dotenv is a hard dependency, but degrade safely
    def load_dotenv(*_args, **_kwargs) -> bool:
        return False


DEFAULT_MODEL = "deepseek-v3.1:671b"
DEFAULT_HOST = "https://ollama.com"
DEFAULT_SANDBOX = "mew_sandbox"

# OpenAI-compatible providers for the main brain (besides Ollama).
DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_ALIBABA_BASE_URL = "https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
DEFAULT_ALIBABA_MODEL = "qwen3.7-max"


@dataclass
class Config:
    """Runtime configuration for the assistant."""

    api_key: str | None
    model: str = DEFAULT_MODEL
    host: str = DEFAULT_HOST
    # Which backend serves the main brain: "ollama" | "gemini" | "alibaba".
    # The session picker (or MEW_PROVIDER) sets this; build_client routes on it.
    provider: str = "ollama"
    # Google AI Studio (OpenAI-compatible). Key read from env only (SECURITY-12).
    gemini_api_key: str | None = None
    gemini_base_url: str = DEFAULT_GEMINI_BASE_URL
    gemini_model: str = DEFAULT_GEMINI_MODEL
    # Alibaba Cloud Model Studio (Qwen, OpenAI-compatible). Key read from env only.
    alibaba_api_key: str | None = None
    alibaba_base_url: str = DEFAULT_ALIBABA_BASE_URL
    alibaba_model: str = DEFAULT_ALIBABA_MODEL
    # Mem0 runs in-process. The embedder (bge-m3, 1024-dim) is served by a local
    # Ollama; the fact-extraction LLM is deepseek on Ollama Cloud via its
    # OpenAI-compatible endpoint (the cloud chat host itself can't serve /v1-style
    # embeddings, so embedder and LLM point at different places by design — DD-1).
    embed_host: str = "http://localhost:11434"
    embed_model: str = "bge-m3"
    mem0_llm_base_url: str = "https://ollama.com/v1"
    # Whether Mem0 runs its LLM fact-extraction step. Off by default: memories are
    # stored verbatim and recalled by bge-m3 embeddings (no LLM, no cost, no 403).
    # The session model picker can turn it on and choose the extraction model.
    mem0_infer: bool = False
    # Whether new memories pass through the semantic-upsert judge (DD-1): an LLM
    # compares each write to the nearest existing memories and dedupes / overwrites
    # superseded facts / drops non-facts, instead of blindly appending. On by
    # default; costs one extra (background) LLM call per remembered turn. The judge
    # reuses the Mem0 extraction LLM config (mem0_llm_*).
    mem0_smart_upsert: bool = True
    # Which backend extracts facts: "ollama" (deepseek on Cloud / a local model)
    # or "gemini" (gemini-2.5-flash via Google AI Studio's OpenAI-compatible API).
    # Both reach Mem0 through its "openai" provider when cloud; only the base_url +
    # key differ, so the same code path serves both.
    mem0_llm_provider: str = "ollama"
    mem0_llm_model: str = DEFAULT_MODEL
    mem0_llm_host: str = DEFAULT_HOST
    mem0_llm_is_cloud: bool = True
    # API key for the extraction LLM's endpoint (Ollama key for cloud deepseek,
    # Gemini key for gemini-*). Resolved per provider in load_config / the picker.
    mem0_llm_api_key: str | None = None
    sandbox_dir: Path = field(default_factory=lambda: Path(DEFAULT_SANDBOX))
    # Bounded-repair policy (Q7): retry a failing step up to N times, then ask the user.
    max_repair_attempts: int = 2
    # Max plan/act/observe iterations per user turn (safety bound on the agent loop).
    max_agent_steps: int = 8
    # Sub-agent teams (§4): Mew can spawn a bounded crew of read-only workers.
    subagents_enabled: bool = True
    max_subagents: int = 5          # hard ceiling on crew size per spawn
    subagent_steps: int = 6         # plan/act/observe bound for each worker
    subagents_parallel: bool = True  # run the crew concurrently ("ช่วยกัน")
    # When True, tool calls that mutate state still require confirmation (FR-5).
    require_confirmation: bool = True
    language: str = "th"
    log_level: str = "INFO"

    def __post_init__(self) -> None:
        # Coerce sandbox_dir to Path so callers can pass a plain string safely.
        if not isinstance(self.sandbox_dir, Path):
            self.sandbox_dir = Path(self.sandbox_dir)

    @property
    def has_api_key(self) -> bool:
        return bool(self.api_key and self.api_key.strip())

    @property
    def active_key_env(self) -> str:
        """Name of the env var that holds the active provider's API key."""
        return {
            "gemini": "GEMINI_API_KEY",
            "alibaba": "ALIBABA_API_KEY",
        }.get((self.provider or "ollama").lower(), "OLLAMA_API_KEY")

    @property
    def has_active_key(self) -> bool:
        """Whether the API key for the *currently selected* brain provider is set."""
        key = {
            "gemini": self.gemini_api_key,
            "alibaba": self.alibaba_api_key,
        }.get((self.provider or "ollama").lower(), self.api_key)
        return bool(key and key.strip())


def _get_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _get_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_config(env_path: str | os.PathLike[str] | None = None) -> Config:
    """Load configuration from the environment (and a .env file if present)."""
    load_dotenv(env_path)  # loads .env from CWD by default; never overrides real env

    sandbox = Path(os.environ.get("MEW_SANDBOX_DIR", DEFAULT_SANDBOX)).expanduser()

    ollama_api_key = os.environ.get("OLLAMA_API_KEY")
    gemini_api_key = os.environ.get("GEMINI_API_KEY")
    gemini_base_url = os.environ.get("GEMINI_BASE_URL", DEFAULT_GEMINI_BASE_URL)
    gemini_model = os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)

    # Mem0 fact-extraction LLM: pick the backend, then resolve its model + endpoint
    # + key. Gemini reuses the Gemini brain's OpenAI-compatible endpoint/key.
    mem0_provider = os.environ.get("MEW_MEM0_LLM_PROVIDER", "ollama").strip().lower()
    if mem0_provider == "gemini":
        mem0_llm_model = os.environ.get("MEW_MEM0_LLM_MODEL", gemini_model)
        # Honour an explicit override, but ignore a leftover Ollama-style endpoint
        # (the old default) so Gemini never gets pointed at ollama.com by mistake.
        explicit = os.environ.get("MEW_MEM0_LLM_BASE_URL", "").strip()
        mem0_llm_base_url = explicit if explicit and "ollama.com" not in explicit else gemini_base_url
        mem0_llm_api_key = gemini_api_key
    else:  # ollama (deepseek on Cloud by default)
        mem0_provider = "ollama"
        mem0_llm_model = os.environ.get("MEW_MEM0_LLM_MODEL", DEFAULT_MODEL)
        mem0_llm_base_url = os.environ.get("MEW_MEM0_LLM_BASE_URL", "https://ollama.com/v1")
        mem0_llm_api_key = ollama_api_key

    return Config(
        api_key=ollama_api_key,
        model=os.environ.get("MEW_MODEL", DEFAULT_MODEL),
        host=os.environ.get("OLLAMA_HOST", DEFAULT_HOST),
        provider=os.environ.get("MEW_PROVIDER", "ollama"),
        gemini_api_key=gemini_api_key,
        gemini_base_url=gemini_base_url,
        gemini_model=gemini_model,
        alibaba_api_key=os.environ.get("ALIBABA_API_KEY"),
        alibaba_base_url=os.environ.get("ALIBABA_BASE_URL", DEFAULT_ALIBABA_BASE_URL),
        alibaba_model=os.environ.get("ALIBABA_MODEL", DEFAULT_ALIBABA_MODEL),
        embed_host=os.environ.get("MEW_EMBED_HOST", "http://localhost:11434"),
        embed_model=os.environ.get("MEW_EMBED_MODEL", "bge-m3"),
        mem0_llm_provider=mem0_provider,
        mem0_llm_model=mem0_llm_model,
        mem0_llm_base_url=mem0_llm_base_url,
        mem0_llm_api_key=mem0_llm_api_key,
        mem0_infer=_get_bool("MEW_MEM0_INFER", False),
        mem0_smart_upsert=_get_bool("MEW_MEM0_SMART_UPSERT", True),
        sandbox_dir=sandbox,
        max_repair_attempts=_get_int("MEW_MAX_REPAIR", 2),
        max_agent_steps=_get_int("MEW_MAX_STEPS", 8),
        subagents_enabled=_get_bool("MEW_SUBAGENTS", True),
        max_subagents=_get_int("MEW_MAX_SUBAGENTS", 5),
        subagent_steps=_get_int("MEW_SUBAGENT_STEPS", 6),
        subagents_parallel=_get_bool("MEW_SUBAGENTS_PARALLEL", True),
        require_confirmation=_get_bool("MEW_REQUIRE_CONFIRMATION", True),
        language=os.environ.get("MEW_LANGUAGE", "th"),
        log_level=os.environ.get("MEW_LOG_LEVEL", "INFO"),
    )
