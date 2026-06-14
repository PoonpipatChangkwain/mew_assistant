"""§4 Scaling scaffold.

v1 is single-agent, but these abstractions make a run a *shared artifact*:
- :class:`TraceStore` serializes every step to inspectable JSON,
- :class:`Workflow` / :class:`ExecutionState` model resumable, coordinatable runs.

Multiple agents could later coordinate through a shared TraceStore + Workflow
without changing the agent loop.
"""

from .trace import TraceStore, TraceRecord
from .workflow import Workflow, WorkflowStep, ExecutionState, RunStatus

__all__ = [
    "TraceStore",
    "TraceRecord",
    "Workflow",
    "WorkflowStep",
    "ExecutionState",
    "RunStatus",
]
