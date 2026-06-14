"""Assemble the default tool registry for v1 (Q2: shell, file, util)."""

from __future__ import annotations

from .registry import ToolRegistry
from .sandbox import Sandbox
from .util_tools import NOW_TOOL, CALC_TOOL
from .file_tools import make_file_tools
from .shell_tool import make_shell_tool


def build_default_registry(sandbox: Sandbox) -> ToolRegistry:
    """Build a registry with all v1 tools bound to ``sandbox``."""
    registry = ToolRegistry()
    registry.register(NOW_TOOL)
    registry.register(CALC_TOOL)
    for tool in make_file_tools(sandbox):
        registry.register(tool)
    registry.register(make_shell_tool(sandbox))
    return registry
