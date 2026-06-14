"""Ollama Cloud client wrapper (FR-1).

Connects to Ollama Cloud (https://ollama.com) using a bearer API key and exposes:
- :meth:`OllamaClient.chat` — full response with optional tool calls
- :meth:`OllamaClient.stream` — token-by-token streaming for the CLI

All external calls have explicit error handling and a timeout (SECURITY-15).
The API key is never logged (SECURITY-03 / -12).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from ..logging_setup import get_logger
from . import text_protocol

logger = get_logger()

# A chat message is the standard {role, content, ...} dict the Ollama API expects.
ChatMessage = dict[str, Any]


class LLMError(RuntimeError):
    """Raised when the LLM backend fails (network, auth, bad response)."""


def _looks_like_tool_unsupported(message: str) -> bool:
    """Detect the error a model emits when it can't do tool-calling.

    Small local models (e.g. gemma) have chat templates without a tool_calls
    branch; Ollama then fails to build a parser and llama-server exits 500 with
    messages like "unknown test 'tool_calls'" / "Unable to generate parser for
    this template". We use this to retry once without tools instead of erroring.
    """
    m = message.lower()
    if "tool" not in m and "tool_calls" not in m:
        return False
    return any(h in m for h in ("template", "parser", "not support", "tool_calls"))


@dataclass
class ToolCallResult:
    """A tool call requested by the model."""

    name: str
    arguments: dict[str, Any]
    call_id: str | None = None


@dataclass
class ChatResult:
    """Normalized result of a (non-streaming) chat call."""

    content: str
    tool_calls: list[ToolCallResult] = field(default_factory=list)
    raw: Any = None

    @property
    def wants_tools(self) -> bool:
        return bool(self.tool_calls)


class OllamaClient:
    """Thin wrapper over the ``ollama`` Python client, configured for the cloud."""

    def __init__(
        self,
        api_key: str | None,
        model: str,
        host: str = "https://ollama.com",
        timeout: float = 120.0,
    ) -> None:
        self.model = model
        self.host = host
        self._timeout = timeout
        self._client = self._build_client(api_key, host, timeout)
        # DD-4: once a model proves it can't do native tool-calling, stay in the
        # text-protocol fallback for the rest of the session (avoids re-hitting
        # the llama-server 500 — and the latency/log noise — on every turn).
        self._force_text_protocol = False

    @staticmethod
    def _build_client(api_key: str | None, host: str, timeout: float) -> Any:
        try:
            from ollama import Client
        except ImportError as exc:  # pragma: no cover - dependency missing
            raise LLMError(
                "ไม่พบไลบรารี 'ollama' — ติดตั้งด้วย `pip install ollama` ก่อนนะพี่"
            ) from exc

        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        return Client(host=host, headers=headers, timeout=timeout)

    # -- normalization helpers -------------------------------------------------
    @staticmethod
    def _msg_attr(message: Any, key: str, default: Any = None) -> Any:
        """Read a field from a message that may be a dict or an object."""
        if message is None:
            return default
        if isinstance(message, dict):
            return message.get(key, default)
        return getattr(message, key, default)

    @classmethod
    def _parse_tool_calls(cls, message: Any) -> list[ToolCallResult]:
        calls = cls._msg_attr(message, "tool_calls") or []
        parsed: list[ToolCallResult] = []
        for call in calls:
            fn = cls._msg_attr(call, "function", {})
            name = cls._msg_attr(fn, "name", "") or ""
            args = cls._msg_attr(fn, "arguments", {}) or {}
            if isinstance(args, str):
                import json

                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {"_raw": args}
            parsed.append(
                ToolCallResult(
                    name=name,
                    arguments=args if isinstance(args, dict) else {"_value": args},
                    call_id=cls._msg_attr(call, "id"),
                )
            )
        return parsed

    # -- public API ------------------------------------------------------------
    def chat(
        self,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResult:
        """Send a chat request and return a normalized result (no streaming)."""
        if tools and self._force_text_protocol:
            return self._chat_text_protocol(messages, tools, on_token=None)
        try:
            response = self._client.chat(
                model=self.model,
                messages=messages,
                tools=tools or None,
                stream=False,
            )
        except Exception as exc:  # noqa: BLE001 - normalize every backend failure
            if tools and _looks_like_tool_unsupported(str(exc)):
                logger.warning(
                    "Model %s ไม่รองรับ native tools — สลับไปใช้ text-protocol", self.model
                )
                self._force_text_protocol = True
                return self._chat_text_protocol(messages, tools, on_token=None)
            logger.error("Ollama chat failed: %s", exc)
            raise LLMError(f"เรียกโมเดลไม่สำเร็จ: {exc}") from exc

        message = self._msg_attr(response, "message")
        content = self._msg_attr(message, "content", "") or ""
        return ChatResult(
            content=content,
            tool_calls=self._parse_tool_calls(message),
            raw=response,
        )

    def chat_stream(
        self,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]] | None = None,
        on_token: Callable[[str], None] | None = None,
    ) -> ChatResult:
        """Stream a chat response, emitting content tokens via ``on_token``.

        Returns the same normalized :class:`ChatResult` as :meth:`chat`, so the
        agent loop can still detect tool calls. Tool calls arrive on a chunk with
        (usually) empty content, so streaming and native tool-calling coexist.
        """
        parts: list[str] = []
        tool_message: Any = None
        try:
            for chunk in self._client.chat(
                model=self.model, messages=messages, tools=tools or None, stream=True
            ):
                message = self._msg_attr(chunk, "message")
                piece = self._msg_attr(message, "content", "") or ""
                if piece:
                    parts.append(piece)
                    if on_token is not None:
                        on_token(piece)
                if self._msg_attr(message, "tool_calls"):
                    tool_message = message
        except Exception as exc:  # noqa: BLE001
            # The tool-template failure can surface mid-stream too. Fall back to
            # text-protocol so models that can't tool-call natively still get to
            # use tools (DD-4), as long as nothing has been streamed yet.
            if tools and not parts and _looks_like_tool_unsupported(str(exc)):
                logger.warning(
                    "Model %s ไม่รองรับ native tools — สตรีมแบบ text-protocol", self.model
                )
                self._force_text_protocol = True
                return self._chat_text_protocol(messages, tools, on_token=on_token)
            logger.error("Ollama stream failed: %s", exc)
            raise LLMError(f"สตรีมคำตอบไม่สำเร็จ: {exc}") from exc

        return ChatResult(
            content="".join(parts),
            tool_calls=self._parse_tool_calls(tool_message) if tool_message else [],
            raw=None,
        )

    # -- text-protocol fallback (DD-4) -----------------------------------------
    def _chat_text_protocol(
        self,
        messages: list[ChatMessage],
        tools: list[dict[str, Any]],
        on_token: Callable[[str], None] | None,
    ) -> ChatResult:
        """Run a turn without native tools: tools are described in the prompt and
        the model answers with protocol JSON, which we parse back into tool calls.

        Streaming is buffered here: we can't tell mid-stream whether the output is
        a tool call (JSON we must hide) or a final answer, so we collect it all,
        then emit the plain text via ``on_token`` only when it isn't a tool call.
        """
        tp_messages = text_protocol.to_text_protocol_messages(messages, tools)
        try:
            if on_token is not None:
                parts: list[str] = []
                for chunk in self._client.chat(
                    model=self.model, messages=tp_messages, stream=True
                ):
                    piece = self._msg_attr(self._msg_attr(chunk, "message"), "content", "") or ""
                    if piece:
                        parts.append(piece)
                content = "".join(parts)
            else:
                response = self._client.chat(
                    model=self.model, messages=tp_messages, stream=False
                )
                content = self._msg_attr(self._msg_attr(response, "message"), "content", "") or ""
        except Exception as exc:  # noqa: BLE001 - normalize every backend failure
            logger.error("Ollama text-protocol call failed: %s", exc)
            raise LLMError(f"เรียกโมเดลไม่สำเร็จ: {exc}") from exc

        text, parsed = text_protocol.parse_response(content)
        tool_calls = [
            ToolCallResult(name=c["name"], arguments=c["arguments"]) for c in parsed
        ]
        # Only surface plain text to the user; tool-call JSON is suppressed.
        if not tool_calls and on_token is not None and text:
            on_token(text)
        return ChatResult(content=text, tool_calls=tool_calls, raw=None)
