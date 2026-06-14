"""Bounded repair policy (FR-4, Q7).

When a tool step fails, Mew may retry up to ``max_attempts`` times before giving
up and asking the user. This policy just owns the counting/decision so the agent
loop stays readable; the actual "retry" is the model reacting to the failure
observation on the next step.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RepairPolicy:
    """Tracks failed attempts per tool and decides whether to keep trying."""

    max_attempts: int = 2
    _failures: dict[str, int] = field(default_factory=dict)

    def record_failure(self, tool: str) -> int:
        """Record a failure for ``tool`` and return its new failure count."""
        self._failures[tool] = self._failures.get(tool, 0) + 1
        return self._failures[tool]

    def record_success(self, tool: str) -> None:
        self._failures.pop(tool, None)

    def should_retry(self, tool: str) -> bool:
        """True if ``tool`` has not yet exhausted its repair budget."""
        return self._failures.get(tool, 0) < self.max_attempts

    def exhausted(self, tool: str) -> bool:
        return not self.should_retry(tool)
