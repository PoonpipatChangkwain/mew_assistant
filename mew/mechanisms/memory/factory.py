"""Memory factory — assemble the long-term store + USER.md (DD-1).

Mem0 runs in-process (fully local: bge-m3 embedder on local Ollama + deepseek on
Ollama Cloud for extraction + embedded Qdrant). Its import/init is heavy, so we
never build it on the calling thread at startup — that's what made ``python
main.py`` hang for tens of seconds before the banner. Instead :class:`LazyMemoryStore`
warms Mem0 up on a background thread while the user reads the banner, and any
memory call simply waits for that warm-up (or triggers it) on first use. If Mem0
can't initialise, it transparently falls back to the JSON store.
"""

from __future__ import annotations

import queue
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ...config import Config
from ...logging_setup import get_logger
from .base import MemoryStore, SimpleJsonStore
from .user_facts import UserFacts

logger = get_logger()


class LazyMemoryStore(MemoryStore):
    """Builds the heavy store (Mem0) once, then serves reads directly and writes
    through a background worker so chat turns never stall on fact extraction.

    Startup calls :meth:`ensure_ready` (which the CLI wraps in a visible timer):
    it blocks until Mem0 is initialised, so by the time the chat loop runs, reads
    are instant. If ``builder`` raises, we fall back to ``fallback`` transparently.
    Writes are queued and drained by a daemon worker — ``remember`` returns at once.
    """

    def __init__(
        self,
        builder: Callable[[], MemoryStore],
        fallback: MemoryStore,
    ) -> None:
        self._builder = builder
        self._fallback = fallback
        self._store: MemoryStore | None = None
        self._lock = threading.Lock()
        self._writes: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self._worker_started = False

    def ensure_ready(self) -> MemoryStore:
        """Build the real store (blocking, idempotent). Falls back to JSON on error."""
        if self._store is not None:
            return self._store
        with self._lock:
            if self._store is None:  # re-check inside the lock
                try:
                    self._store = self._builder()
                    logger.info("Long-term memory: Mem0 ready (%s)", self._store.backend)
                except Exception as exc:  # noqa: BLE001 - any init failure → fallback
                    logger.info(
                        "Mem0 unavailable (%s: %s); using JSON memory fallback. "
                        "ตรวจว่า `ollama pull bge-m3` แล้ว และตั้ง OLLAMA_API_KEY",
                        type(exc).__name__,
                        exc,
                    )
                    self._store = self._fallback
        return self._store

    def _write_worker(self) -> None:
        store = self.ensure_ready()
        while True:
            text, kind = self._writes.get()
            try:
                store.remember(text, kind=kind)
            except Exception as exc:  # noqa: BLE001 - a bad write must not kill the worker
                logger.warning("Background remember failed: %s", exc)
            finally:
                self._writes.task_done()

    def remember(self, text: str, kind: str = "fact") -> None:
        """Queue a write; the background worker persists it (never blocks a turn)."""
        text = (text or "").strip()
        if not text:
            return
        if not self._worker_started:
            self._worker_started = True
            threading.Thread(target=self._write_worker, name="mem0-writer", daemon=True).start()
        self._writes.put((text, kind))

    def recall(self, query: str, limit: int = 5) -> list[str]:
        return self.ensure_ready().recall(query, limit=limit)

    def all(self) -> list[str]:
        return self.ensure_ready().all()

    def consolidate(self):
        # Drain any queued writes first so the clean-up sees the latest state
        # (an explicit, user-triggered command — fine to block briefly).
        if self._worker_started:
            self._writes.join()
        return self.ensure_ready().consolidate()

    @property
    def backend(self) -> str:
        return self._store.backend if self._store is not None else "Mew memory (กำลังโหลด…)"


@dataclass
class MemoryBundle:
    """Everything the agent needs for memory: long-term store + user facts."""

    store: MemoryStore
    user_facts: UserFacts

    def build_context(self, query: str, limit: int = 5) -> str:
        """Assemble the memory context block injected into the system prompt."""
        parts: list[str] = []
        facts = self.user_facts.read().strip()
        if facts:
            parts.append("ข้อมูลผู้ใช้ (USER.md):\n" + facts)
        recalled = self.store.recall(query, limit=limit)
        if recalled:
            bullets = "\n".join(f"- {m}" for m in recalled)
            parts.append("ความจำที่เกี่ยวข้อง:\n" + bullets)
        return "\n\n".join(parts)


def _build_judge(config: Config):
    """Build the LLM client the semantic-upsert judge uses (reuses mem0_llm_*).

    Best-effort: if the client can't be constructed (missing dep / bad config) we
    return None so the store falls back to a plain add rather than losing Mem0
    entirely. Mirrors how Mem0Store.create picks cloud vs. local for its own LLM.
    """
    try:
        if config.mem0_llm_is_cloud:
            from ...llm.openai_client import OpenAICompatibleClient

            return OpenAICompatibleClient(
                api_key=config.mem0_llm_api_key,
                model=config.mem0_llm_model,
                base_url=config.mem0_llm_base_url,
                provider=config.mem0_llm_provider,
            )
        from ...llm.ollama_client import OllamaClient

        return OllamaClient(
            api_key=config.mem0_llm_api_key,
            model=config.mem0_llm_model,
            host=config.mem0_llm_host,
        )
    except Exception as exc:  # noqa: BLE001 - upsert is optional; never block memory
        logger.warning("Could not build upsert judge (%s); writes will be plain adds", exc)
        return None


def build_memory(config: Config, prefer_mem0: bool = True) -> MemoryBundle:
    """Build the memory bundle. Mem0 loads lazily/in the background; JSON is the
    fallback if Mem0 can't initialise."""
    sandbox = config.sandbox_dir
    user_facts = UserFacts(sandbox / "USER.md")
    json_store = SimpleJsonStore(sandbox / "memories.json")

    if not prefer_mem0:
        return MemoryBundle(store=json_store, user_facts=user_facts)

    def _build_mem0() -> MemoryStore:
        from .mem0_store import Mem0Store

        return Mem0Store.create(
            api_key=config.mem0_llm_api_key,
            llm_model=config.mem0_llm_model,
            llm_host=config.mem0_llm_host,
            llm_is_cloud=config.mem0_llm_is_cloud,
            llm_base_url=config.mem0_llm_base_url,
            infer=config.mem0_infer,
            judge=_build_judge(config) if config.mem0_smart_upsert else None,
            embed_host=config.embed_host,
            embed_model=config.embed_model,
            vector_store_path=sandbox / "qdrant",
        )

    lazy = LazyMemoryStore(builder=_build_mem0, fallback=json_store)
    # The CLI calls store.ensure_ready() behind a visible timer before the chat
    # loop starts, so the heavy init is transparent rather than a silent hang.
    return MemoryBundle(store=lazy, user_facts=user_facts)
