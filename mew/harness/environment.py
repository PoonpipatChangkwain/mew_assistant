"""Environment abstraction (§2).

The single uniform surface between the agent and the outside world. Every tool
is reached through :meth:`Environment.execute`, which:
1. looks the tool up in the registry,
2. runs the permission guard (denylist + confirm-before-run) for dangerous tools,
3. executes the handler with explicit error handling,
4. returns a typed, inspectable :class:`Observation`.

Nothing else in the system calls tool handlers directly — that is what makes the
boundary inspectable and safe.
"""

from __future__ import annotations

from typing import Any

from ..logging_setup import get_logger
from ..tools.permission import PermissionDecision, PermissionGuard
from ..tools.registry import ToolError, ToolRegistry
from .types import Observation, ToolCall

logger = get_logger()


class ToolNotFound(Exception):
    """Raised when the model calls a tool that is not registered."""


class Environment:
    """Mediates all tool execution for the agent."""

    def __init__(self, registry: ToolRegistry, guard: PermissionGuard) -> None:
        self.registry = registry
        self.guard = guard

    def tool_specs(self) -> list[dict[str, Any]]:
        """The tool payload to hand the model (for native tool-calling)."""
        return self.registry.specs()

    def describe_tools(self) -> str:
        """Human/LLM-readable list of tools (used by the text-protocol fallback)."""
        lines = []
        for name in self.registry.names():
            tool = self.registry.get(name)
            if tool:
                lines.append(f"- {name}: {tool.description}")
        return "\n".join(lines)

    def execute(self, call: ToolCall) -> Observation:
        """Run a tool call and return an Observation (never raises for tool errors)."""
        tool = self.registry.get(call.name)
        if tool is None:
            logger.warning("Unknown tool requested: %s", call.name)
            return Observation(
                tool=call.name,
                output=f"ไม่รู้จักเครื่องมือ '{call.name}'",
                ok=False,
                error="tool_not_found",
            )

        # 1) Static denylist (shell only) — deny by default on abuse cases.
        if tool.name == "shell":
            command = str(call.arguments.get("command", ""))
            if self.guard.check_command(command) is PermissionDecision.DENY:
                logger.warning("Blocked dangerous command by denylist")
                return Observation(
                    tool=tool.name,
                    output="คำสั่งนี้อันตรายเกินไป มิวไม่รันให้นะ 🙅‍♀️",
                    ok=False,
                    error="denylisted",
                )

        # 2) Confirm-before-run for dangerous tools.
        if not self.guard.confirm(tool.preview(call.arguments), tool.dangerous):
            logger.info("User declined tool: %s", tool.name)
            return Observation(
                tool=tool.name,
                output="ผู้ใช้ไม่อนุญาตให้ทำขั้นตอนนี้",
                ok=False,
                error="denied_by_user",
            )

        # 3) Execute with explicit error handling (fail closed on unexpected errors).
        try:
            output = tool.handler(call.arguments)
            return Observation(tool=tool.name, output=output, ok=True)
        except ToolError as exc:
            logger.info("Tool %s reported error: %s", tool.name, exc)
            return Observation(tool=tool.name, output=str(exc), ok=False, error="tool_error")
        except Exception as exc:  # noqa: BLE001 - boundary: never crash the loop
            logger.exception("Unexpected error in tool %s", tool.name)
            return Observation(
                tool=tool.name,
                output="เกิดข้อผิดพลาดภายในขณะรันเครื่องมือ",  # generic to user (SECURITY-09)
                ok=False,
                error=f"internal:{type(exc).__name__}",
            )
