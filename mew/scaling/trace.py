"""TraceStore — append-only run traces as inspectable JSON (§4).

Each user turn becomes a trace file under ``<sandbox>/traces/``. Steps are
appended as they happen, so a run is a durable, shareable artifact that another
agent (or a human) can read back. Trace writes never crash the assistant.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..logging_setup import get_logger

logger = get_logger()


@dataclass
class TraceRecord:
    """One trace = one user turn, holding an ordered list of events."""

    trace_id: str
    goal: str
    events: list[dict[str, Any]] = field(default_factory=list)

    def add(self, event: dict[str, Any]) -> None:
        self.events.append(event)

    def to_dict(self) -> dict[str, Any]:
        return {"trace_id": self.trace_id, "goal": self.goal, "events": self.events}


class TraceStore:
    """Persists trace records under the sandbox."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self._counter = 0
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:  # tracing is best-effort
            logger.warning("Cannot create trace dir: %s", exc)

    def new_trace(self, goal: str) -> TraceRecord:
        """Start a new trace. The id is deterministic within a session (no clock)."""
        self._counter += 1
        trace_id = f"trace-{self._counter:04d}"
        return TraceRecord(trace_id=trace_id, goal=goal)

    def save(self, record: TraceRecord) -> Path | None:
        """Write the trace to disk; return the path, or None on failure."""
        path = self.root / f"{record.trace_id}.json"
        try:
            path.write_text(
                json.dumps(record.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return path
        except OSError as exc:
            logger.warning("Cannot save trace %s: %s", record.trace_id, exc)
            return None
