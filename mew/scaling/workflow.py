"""Workflow + ExecutionState abstractions (§4 scaffold).

A :class:`Workflow` is an ordered list of named steps; :class:`ExecutionState`
tracks progress through it and is serializable, so a run can be paused, inspected,
resumed, or handed to another agent. v1 uses this to model a single agent's run;
the shape is intentionally multi-agent friendly (each step can name an ``agent``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class RunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass
class WorkflowStep:
    """A unit of work in a workflow, optionally assigned to a named agent."""

    name: str
    description: str = ""
    agent: str = "mew"  # which agent owns this step (multi-agent ready)
    status: RunStatus = RunStatus.PENDING
    result: Any = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "agent": self.agent,
            "status": self.status.value,
            "result": self.result,
        }


@dataclass
class Workflow:
    """An ordered, inspectable plan shared across agents."""

    goal: str
    steps: list[WorkflowStep] = field(default_factory=list)

    def add_step(self, name: str, description: str = "", agent: str = "mew") -> WorkflowStep:
        step = WorkflowStep(name=name, description=description, agent=agent)
        self.steps.append(step)
        return step

    def to_dict(self) -> dict[str, Any]:
        return {"goal": self.goal, "steps": [s.to_dict() for s in self.steps]}


@dataclass
class ExecutionState:
    """Tracks where a workflow run currently is (serializable / resumable)."""

    workflow: Workflow
    cursor: int = 0
    status: RunStatus = RunStatus.PENDING

    @property
    def current(self) -> WorkflowStep | None:
        if 0 <= self.cursor < len(self.workflow.steps):
            return self.workflow.steps[self.cursor]
        return None

    def advance(self, result: Any = None, status: RunStatus = RunStatus.DONE) -> None:
        step = self.current
        if step is not None:
            step.status = status
            step.result = result
        self.cursor += 1
        if self.cursor >= len(self.workflow.steps):
            self.status = RunStatus.DONE

    def to_dict(self) -> dict[str, Any]:
        return {
            "workflow": self.workflow.to_dict(),
            "cursor": self.cursor,
            "status": self.status.value,
        }
