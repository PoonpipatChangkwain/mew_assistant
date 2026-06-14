"""Tool registry + sandboxed tools (FR-4 tools, FR-5 permission, FR-6 sandbox)."""

from .registry import Tool, ToolRegistry, ToolError, tool_spec
from .sandbox import Sandbox, SandboxViolation
from .permission import PermissionGuard, PermissionDecision
from .builtins import build_default_registry

__all__ = [
    "Tool",
    "ToolRegistry",
    "ToolError",
    "tool_spec",
    "Sandbox",
    "SandboxViolation",
    "PermissionGuard",
    "PermissionDecision",
    "build_default_registry",
]
