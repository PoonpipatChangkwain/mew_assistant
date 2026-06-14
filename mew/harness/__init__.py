"""§2 Harness Interface — typed structures + Environment abstraction.

This is the layer where the model's output becomes *executable and inspectable*
structures (Thought / ToolCall / Action / Observation) instead of raw text, and
where every tool is reached through one uniform :class:`Environment` interface.
"""

from .types import Thought, ToolCall, Action, Observation, StepResult, StepStatus
from .environment import Environment, ToolNotFound

__all__ = [
    "Thought",
    "ToolCall",
    "Action",
    "Observation",
    "StepResult",
    "StepStatus",
    "Environment",
    "ToolNotFound",
]
