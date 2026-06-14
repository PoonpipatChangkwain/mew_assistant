"""Mem0 adapter (DD-1) — in-process long-term memory, fully local (no Docker).

Mem0 is configured for Mew's split setup:

- **Embedder**: ``bge-m3`` on the local Ollama (1024-dim, strong Thai). Pull it
  once with ``ollama pull bge-m3``.
- **LLM (fact extraction)**: ``deepseek`` on Ollama Cloud, reached through its
  OpenAI-compatible ``/v1`` endpoint (Mem0's native "ollama" provider can't send
  the bearer token, so we use the "openai" provider pointed at the cloud).
- **Vector store**: Qdrant in *embedded* mode — a local on-disk folder, no server
  to run. Lives under the sandbox so memories persist between runs.

Mem0's import + first init is heavy; :func:`build_memory` wraps this store so the
work happens lazily/in the background instead of blocking startup.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ...logging_setup import get_logger
from .base import ConsolidationReport, MemoryStore
from .upsert import (
    SIM_THRESHOLD,
    SIM_TOP_K,
    ExistingMemory,
    Judge,
    decide_consolidation,
    decide_upsert,
)

logger = get_logger()

DEFAULT_USER_ID = "default_user"
# bge-m3 produces 1024-dimensional embeddings; Qdrant's collection must match.
BGE_M3_DIMS = 1024


class Mem0Store(MemoryStore):
    """Wraps a Mem0 ``Memory`` instance behind the :class:`MemoryStore` contract."""

    def __init__(
        self,
        memory: Any,
        user_id: str = DEFAULT_USER_ID,
        infer: bool = False,
        judge: Judge | None = None,
    ) -> None:
        self._mem = memory
        self._user_id = user_id
        self._infer = infer
        # When a judge LLM is wired in, writes go through the semantic-upsert path
        # (dedupe / overwrite superseded facts / drop junk) instead of a raw add.
        self._judge = judge

    @classmethod
    def create(
        cls,
        *,
        api_key: str | None,
        llm_model: str,
        llm_host: str,
        llm_is_cloud: bool = True,
        llm_base_url: str = "https://ollama.com/v1",
        infer: bool = False,
        judge: Judge | None = None,
        embed_host: str,
        embed_model: str = "bge-m3",
        embed_dims: int = BGE_M3_DIMS,
        vector_store_path: Path | str,
        user_id: str = DEFAULT_USER_ID,
    ) -> "Mem0Store":
        """Build a fully-local Mem0 store. Raises on any failure (caller falls back).

        The extraction LLM is only used when ``infer`` is True. ``llm_is_cloud``
        picks the provider: a cloud model talks to Ollama Cloud's OpenAI-compatible
        endpoint (``llm_base_url``, needs ``api_key``); a local model talks to the
        Ollama at ``llm_host``. ``embed_host`` is the local Ollama serving
        ``bge-m3``; ``vector_store_path`` is a folder for the embedded Qdrant.

        ``judge`` (optional) enables the semantic-upsert path: each write is first
        compared against the nearest existing memories by an LLM that dedupes,
        overwrites superseded facts, and drops non-facts. It is independent of
        ``infer`` (which is Mem0's *own* extraction) — when a judge is given we do
        our own extraction and always ``add`` verbatim.
        """
        from mem0 import Memory  # lazy: only when Mem0 is actually requested

        path = Path(vector_store_path)
        path.mkdir(parents=True, exist_ok=True)

        if llm_is_cloud:
            llm_cfg = {
                "provider": "openai",
                "config": {
                    "model": llm_model,
                    "openai_base_url": llm_base_url,
                    "api_key": api_key or "",
                    "temperature": 0.1,
                },
            }
        else:
            llm_cfg = {
                "provider": "ollama",
                "config": {
                    "model": llm_model,
                    "ollama_base_url": llm_host,
                    "temperature": 0.1,
                },
            }

        config = {
            "llm": llm_cfg,
            "embedder": {
                "provider": "ollama",
                "config": {
                    "model": embed_model,
                    "ollama_base_url": embed_host,
                    "embedding_dims": embed_dims,
                },
            },
            "vector_store": {
                "provider": "qdrant",
                "config": {
                    "collection_name": "mew_memories",
                    # Embedded Qdrant: a local path, no server process.
                    "path": str(path),
                    "embedding_model_dims": embed_dims,
                },
            },
        }
        memory = Memory.from_config(config)
        return cls(memory=memory, user_id=user_id, infer=infer, judge=judge)

    def remember(self, text: str, kind: str = "fact") -> None:
        text = (text or "").strip()
        if not text:
            return
        # Preferred path: let the judge dedupe / overwrite / drop-junk before write.
        # It runs on the background memory worker, so the per-write LLM latency never
        # touches a chat turn. Any failure inside falls through to a plain add below.
        if self._judge is not None and self._semantic_upsert(text, kind):
            return
        try:
            # infer=False stores the text verbatim and skips Mem0's LLM
            # fact-extraction step — recall is driven purely by bge-m3 embeddings.
            # This removes the LLM dependency (no 403/subscription, no cost, no
            # per-write latency); semantic search still works via the embedder.
            # When the session picker enables extraction, infer=True is used.
            self._mem.add(
                text, user_id=self._user_id, metadata={"kind": kind}, infer=self._infer
            )
        except Exception as exc:  # noqa: BLE001 - memory must not crash a turn
            logger.warning("Mem0 add failed: %s", exc)

    def _semantic_upsert(self, text: str, kind: str) -> bool:
        """Dedupe/overwrite/skip via the judge. Returns True if it handled the
        write (incl. a deliberate skip/noop), False to fall back to a plain add."""
        try:
            existing = self._search_existing(text)
            decision = decide_upsert(text, existing, self._judge)
            if decision.is_skip:
                logger.info("Memory skipped (not a durable fact): %.80s", text)
                return True
            if decision.is_noop:
                logger.info("Memory unchanged (already known): %.80s", text)
                return True
            if decision.action == "update" and decision.target_id:
                # Overwrite the stale/superseded memory in place (the milk case).
                self._mem.update(decision.target_id, decision.fact)
                logger.info("Memory overwritten id=%s: %.80s", decision.target_id, decision.fact)
                return True
            # action == "add": store the distilled fact verbatim (we did extraction).
            self._mem.add(
                decision.fact or text,
                user_id=self._user_id,
                metadata={"kind": kind},
                infer=False,
            )
            return True
        except Exception as exc:  # noqa: BLE001 - never let upsert crash a write
            logger.warning("Semantic upsert failed (%s); storing verbatim", exc)
            return False

    def _search_existing(self, text: str) -> list[ExistingMemory]:
        """Nearest existing memories (with ids) that might duplicate ``text``."""
        try:
            result = self._mem.search(
                text,
                filters={"user_id": self._user_id},
                top_k=SIM_TOP_K,
                threshold=SIM_THRESHOLD,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Mem0 search (upsert) failed: %s", exc)
            return []
        items = result.get("results", []) if isinstance(result, dict) else result
        out: list[ExistingMemory] = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            mid = item.get("id")
            mem = item.get("memory") or item.get("text") or item.get("data")
            if mid and mem:
                out.append(ExistingMemory(id=str(mid), text=str(mem)))
        return out

    def recall(self, query: str, limit: int = 5) -> list[str]:
        # Mem0 2.x: per-user scoping moved from user_id= to filters=, and the
        # result cap from limit= to top_k=.
        try:
            result = self._mem.search(
                query, filters={"user_id": self._user_id}, top_k=limit
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Mem0 search failed: %s", exc)
            return []
        return self._extract_texts(result)

    def all(self) -> list[str]:
        try:
            result = self._mem.get_all(filters={"user_id": self._user_id}, top_k=1000)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Mem0 get_all failed: %s", exc)
            return []
        return self._extract_texts(result)

    def consolidate(self) -> ConsolidationReport:
        """Sweep the whole store once: drop junk, collapse duplicates, fix stale
        facts. Needs the judge; without it the backend reports unsupported."""
        if self._judge is None:
            return ConsolidationReport(supported=False)
        memories = self._all_with_ids()
        if not memories:
            return ConsolidationReport(deleted=0, rewritten=0)
        plan = decide_consolidation(memories, self._judge)
        deleted = rewritten = 0
        for mid in plan.delete_ids:
            try:
                self._mem.delete(mid)
                deleted += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("Consolidate delete id=%s failed: %s", mid, exc)
        for mid, fact in plan.rewrites:
            try:
                self._mem.update(mid, fact)
                rewritten += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("Consolidate update id=%s failed: %s", mid, exc)
        logger.info("Memory consolidated: deleted=%d rewritten=%d", deleted, rewritten)
        return ConsolidationReport(deleted=deleted, rewritten=rewritten)

    def _all_with_ids(self) -> list[ExistingMemory]:
        """Every stored memory with its id (for whole-store consolidation)."""
        try:
            result = self._mem.get_all(filters={"user_id": self._user_id}, top_k=1000)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Mem0 get_all (consolidate) failed: %s", exc)
            return []
        items = result.get("results", []) if isinstance(result, dict) else result
        out: list[ExistingMemory] = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            mid = item.get("id")
            mem = item.get("memory") or item.get("text") or item.get("data")
            if mid and mem:
                out.append(ExistingMemory(id=str(mid), text=str(mem)))
        return out

    @staticmethod
    def _extract_texts(result: Any) -> list[str]:
        """Mem0 returns either a list or a {'results': [...]} dict across versions."""
        items = result.get("results", []) if isinstance(result, dict) else result
        texts: list[str] = []
        for item in items or []:
            if isinstance(item, dict):
                memory = item.get("memory") or item.get("text") or item.get("data")
                if memory:
                    texts.append(str(memory))
            elif item:
                texts.append(str(item))
        return texts
