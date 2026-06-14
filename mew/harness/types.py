"""Typed harness structures (§2).

The model emits free-form text + tool calls; the harness turns those into these
inspectable, serializable objects so the rest of the system reasons over data,
not strings.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


@dataclass(frozen=True)
class Thought:
    """The model's reasoning text for a step (the 'reasoning' part of the loop)."""

    text: str
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {"type": "thought", "text": self.text, "created_at": self.created_at}


@dataclass(frozen=True)
class ToolCall:
    """A request to invoke a named tool with arguments (the 'acting' intent)."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    call_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "tool_call",
            "name": self.name,
            "arguments": self.arguments,
            "call_id": self.call_id,
        }


@dataclass(frozen=True)
class Action:
    """A thought paired with the tool call it leads to (a planned step)."""

    thought: Thought | None
    tool_call: ToolCall

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "action",
            "thought": self.thought.to_dict() if self.thought else None,
            "tool_call": self.tool_call.to_dict(),
        }


@dataclass(frozen=True)
class Observation:
    """The result of executing an action — what the environment reported back."""

    tool: str
    output: str
    ok: bool = True
    error: str | None = None
    data: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "observation",
            "tool": self.tool,
            "output": self.output,
            "ok": self.ok,
            "error": self.error,
            "data": self.data,
            "created_at": self.created_at,
        }


class StepStatus(str, Enum):
    OK = "ok"
    FAILED = "failed"
    DENIED = "denied"  # user declined a confirmation prompt


@dataclass
class StepResult:
    """One full plan→act→observe step, fully inspectable for traces (§4)."""

    action: Action
    observation: Observation
    status: StepStatus

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "step_result",
            "status": self.status.value,
            "action": self.action.to_dict(),
            "observation": self.observation.to_dict(),
        }
