"""Tool registry — uniform registration + JSON-schema specs for the model.

Each :class:`Tool` carries a JSON-schema description so the model can call it via
Ollama's native tool-calling. The registry produces the ``tools=[...]`` payload
and dispatches calls by name.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

# A tool handler receives validated arguments and returns a human-readable string.
ToolHandler = Callable[[dict[str, Any]], str]
# Optional preview builder for the confirmation prompt.
PreviewFn = Callable[[dict[str, Any]], str]


class ToolError(Exception):
    """Raised by a tool handler when execution fails (caught → Observation)."""


@dataclass
class Tool:
    """A single capability the assistant can invoke."""

    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema for the arguments object
    handler: ToolHandler
    dangerous: bool = False  # mutates state → requires confirmation
    preview_fn: PreviewFn | None = None

    def spec(self) -> dict[str, Any]:
        """Return the Ollama/OpenAI-style function spec for this tool."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def preview(self, arguments: dict[str, Any]) -> str:
        if self.preview_fn is not None:
            return self.preview_fn(arguments)
        return f"{self.name}({arguments})"


def tool_spec(name: str, description: str, properties: dict[str, Any],
              required: list[str] | None = None) -> dict[str, Any]:
    """Helper to build a JSON-schema parameter object."""
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
    }


class ToolRegistry:
    """Holds tools and dispatches calls by name."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool '{tool.name}' ลงทะเบียนซ้ำ")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def has(self, name: str) -> bool:
        return name in self._tools

    def names(self) -> list[str]:
        return sorted(self._tools)

    def specs(self) -> list[dict[str, Any]]:
        """The ``tools`` payload for an Ollama chat call."""
        return [t.spec() for t in self._tools.values()]

    def __len__(self) -> int:
        return len(self._tools)
