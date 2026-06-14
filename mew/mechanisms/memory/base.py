"""Memory interface + a dependency-free JSON fallback store.

``MemoryStore`` is the abstraction the rest of the system depends on. The default
implementation, :class:`SimpleJsonStore`, persists memories to a JSON file and
does naive keyword recall — so Mew always has working long-term memory even when
Mem0 is not installed/configured (DD-1).
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict
from pathlib import Path

from ...logging_setup import get_logger

logger = get_logger()


@dataclass
class MemoryItem:
    """A single remembered fact/observation about the user or session."""

    text: str
    kind: str = "fact"  # fact | preference | event


@dataclass(frozen=True)
class ConsolidationReport:
    """Result of a one-time store clean-up: how many memories were dropped/merged."""

    deleted: int = 0
    rewritten: int = 0
    supported: bool = True  # False when the backend can't consolidate (no judge)

    @property
    def changed(self) -> int:
        return self.deleted + self.rewritten


class MemoryStore(ABC):
    """Long-term memory contract."""

    @abstractmethod
    def remember(self, text: str, kind: str = "fact") -> None:
        """Persist a new memory."""

    @abstractmethod
    def recall(self, query: str, limit: int = 5) -> list[str]:
        """Return up to ``limit`` memories most relevant to ``query``."""

    @abstractmethod
    def all(self) -> list[str]:
        """Return all stored memory texts."""

    def consolidate(self) -> "ConsolidationReport":
        """One-time clean-up of the whole store (dedupe/overwrite/junk removal).

        Default: not supported (the backend has no judge to reason over facts).
        :class:`mem0_store.Mem0Store` overrides this when a judge is configured.
        """
        return ConsolidationReport(supported=False)

    @property
    def backend(self) -> str:
        return type(self).__name__


class SimpleJsonStore(MemoryStore):
    """File-backed memory with keyword-overlap recall (no external deps)."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._items: list[MemoryItem] = []
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._items = [MemoryItem(**d) for d in raw]
        except (OSError, json.JSONDecodeError, TypeError) as exc:
            logger.warning("Could not load memory file: %s", exc)
            self._items = []

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps([asdict(i) for i in self._items], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.warning("Could not save memory file: %s", exc)

    def remember(self, text: str, kind: str = "fact") -> None:
        text = (text or "").strip()
        if not text:
            return
        if any(i.text == text for i in self._items):  # de-dupe exact repeats
            return
        self._items.append(MemoryItem(text=text, kind=kind))
        self._save()

    @staticmethod
    def _tokens(text: str) -> set[str]:
        return {t for t in text.lower().replace("\n", " ").split() if len(t) > 1}

    def recall(self, query: str, limit: int = 5) -> list[str]:
        q = self._tokens(query)
        if not q or not self._items:
            # No query signal → return most recent memories.
            return [i.text for i in self._items[-limit:]]
        # Score by substring presence as well as token overlap. Thai text has no
        # spaces, so token-set intersection alone misses matches like
        # "กาแฟ" ⊂ "พี่ชอบกาแฟดำ"; substring scoring handles that.
        scored = []
        for idx, item in enumerate(self._items):
            text_l = item.text.lower()
            score = sum(1 for tok in q if tok in text_l)
            scored.append((score, idx, item.text))
        scored.sort(key=lambda s: (s[0], s[1]), reverse=True)
        return [text for score, _, text in scored if score > 0][:limit]

    def all(self) -> list[str]:
        return [i.text for i in self._items]
