"""OpenAI-compatible chat client for external providers (Gemini, Alibaba/Qwen).

Both Google AI Studio and Alibaba Cloud Model Studio expose an OpenAI-compatible
``/v1`` endpoint, so a single client built on the official ``openai`` SDK serves
both — only the base URL, API key and model name differ. The public surface
mirrors :class:`mew.llm.ollama_client.OllamaClient` (``chat`` / ``chat_stream``
returning a :class:`ChatResult`), so the agent loop treats every backend the
same and never needs to know which provider is behind the brain.

All external calls have explicit error handling and a timeout (SECURITY-15); the
API key is passed to the SDK and never logged (SECURITY-03 / -12).
"""

from __future__ import annotations

import json
from typing import Any, Callable

from ..logging_setup import get_logger
from .ollama_client import ChatMessage, ChatResult, LLMError, ToolCallResult

logger = get_logger()


def _friendly_error(provider: str, exc: Exception) -> str:
    """Turn a raw OpenAI-SDK error into a short, actionable Thai message.

    The SDK dumps the whole JSON body by default, which is noise to the user. We
    key off the HTTP status / error code so the CLI can say *what* to fix (top up
    quota, set the key, pick a real model) instead of pasting a 400-char blob.
    """
    status = getattr(exc, "status_code", None)
    code = ""
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        code = str(body.get("code") or "")
    text = f"{code} {exc}".lower()
    label = {"gemini": "Gemini (AI Studio)", "alibaba": "Alibaba (Qwen)"}.get(provider, provider)

    if status == 429 or "quota" in text or "insufficient_quota" in text or "rate" in text:
        return f"โควต้า/เครดิตของ {label} หมดหรือถูกจำกัดชั่วคราว — เติมเครดิตหรือสลับไปใช้ provider อื่นก่อนนะพี่"
    if status in (401, 403) or "api key" in text or "unauthorized" in text or "permission" in text:
        return f"API key ของ {label} ไม่ถูกต้องหรือไม่มีสิทธิ์ — ตรวจค่าใน .env อีกทีนะพี่"
    if status == 404 or "model_not_found" in text or "model not exist" in text:
        return f"ไม่พบโมเดลที่ตั้งไว้สำหรับ {label} — ตรวจชื่อโมเดลใน .env นะพี่"
    return f"เรียก {label} ไม่สำเร็จ: {exc}"


def _parse_args(raw: Any) -> dict[str, Any]:
    """Coerce a tool-call ``arguments`` payload (usually a JSON string) to a dict."""
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {"_raw": raw}
    return parsed if isinstance(parsed, dict) else {"_value": parsed}


class OpenAICompatibleClient:
    """Chat client over any OpenAI-compatible endpoint (Gemini, Qwen, …)."""

    def __init__(
        self,
        api_key: str | None,
        model: str,
        base_url: str,
        timeout: float = 120.0,
        provider: str = "openai",
    ) -> None:
        self.model = model
        self.provider = provider
        self._timeout = timeout
        self._client = self._build_client(api_key, base_url, timeout)

    @staticmethod
    def _build_client(api_key: str | None, base_url: str, timeout: float) -> Any:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - dependency missing
            raise LLMError(
                "ไม่พบไลบรารี 'openai' — ติดตั้งด้วย `pip install openai` ก่อนนะพี่"
            ) from exc
        # The SDK refuses to construct without a key; pass a placeholder so the
        # friendly "ยังไม่ได้ตั้ง key" path in the CLI can surface instead of a crash.
        return OpenAI(api_key=api_key or "missing", base_url=base_url, timeout=timeout)

    # -- message normalization -------------------------------------------------
    def _normalize_messages(self, messages: list[ChatMessage]) -> list[dict[str, Any]]:
        """Rewrite the Ollama-shaped history into strict OpenAI tool-call form.

        The agent builds assistant/tool messages the way Ollama accepts them
        (tool_calls without ids, tool results without ``tool_call_id``). Strict
        OpenAI-compatible endpoints reject that, so here we assign synthetic ids
        to each tool call and pair the following tool results to them by order —
        the agent always appends one tool message per call, in call order.
        """
        out: list[dict[str, Any]] = []
        pending_ids: list[str] = []  # tool_call ids awaiting their tool result
        counter = 0
        for msg in messages:
            role = msg.get("role")
            if role == "assistant" and msg.get("tool_calls"):
                tool_calls = []
                pending_ids = []
                for tc in msg["tool_calls"]:
                    fn = tc.get("function", {}) or {}
                    cid = tc.get("id") or f"call_{counter}"
                    counter += 1
                    args = fn.get("arguments", {})
                    if not isinstance(args, str):
                        args = json.dumps(args, ensure_ascii=False)
                    tool_calls.append(
                        {
                            "id": cid,
                            "type": "function",
                            "function": {"name": fn.get("name", ""), "arguments": args},
                        }
                    )
                    pending_ids.append(cid)
                out.append(
                    {"role": "assistant", "content": msg.get("content") or "", "tool_calls": tool_calls}
                )
            elif role == "tool":
                cid = msg.get("tool_call_id")
                if cid is None and pending_ids:
                    cid = pending_ids.pop(0)
                out.append(
                    {"role": "tool", "tool_call_id": cid or "call_0", "content": msg.get("content", "")}
                )
            else:
                out.append({"role": role, "content": msg.get("content", "")})
        return out

    @staticmethod
    def _parse_tool_calls(message: Any) -> list[ToolCallResult]:
        calls = getattr(message, "tool_calls", None) or []
        parsed: list[ToolCallResult] = []
        for call in calls:
            fn = getattr(call, "function", None)
            name = getattr(fn, "name", "") or ""
            parsed.append(
                ToolCallResult(
                    name=name,
                    arguments=_parse_args(getattr(fn, "arguments", "")),
                    call_id=getattr(call, "id", None),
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
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                messages=self._normalize_messages(messages),
                tools=tools or None,
                stream=False,
            )
        except Exception as exc:  # noqa: BLE001 - normalize every backend failure
            logger.error("%s chat failed: %s", self.provider, exc)
            raise LLMError(_friendly_error(self.provider, exc)) from exc

        message = response.choices[0].message if response.choices else None
        content = getattr(message, "content", "") or ""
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

        Tool-call deltas arrive fragmented and must be reassembled by index;
        content and tool-calling coexist exactly as in :class:`OllamaClient`.
        """
        parts: list[str] = []
        tool_acc: dict[int, dict[str, Any]] = {}
        try:
            stream = self._client.chat.completions.create(
                model=self.model,
                messages=self._normalize_messages(messages),
                tools=tools or None,
                stream=True,
            )
            for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                piece = getattr(delta, "content", None) or ""
                if piece:
                    parts.append(piece)
                    if on_token is not None:
                        on_token(piece)
                for tcd in getattr(delta, "tool_calls", None) or []:
                    slot = tool_acc.setdefault(tcd.index, {"id": None, "name": "", "args": ""})
                    if getattr(tcd, "id", None):
                        slot["id"] = tcd.id
                    fn = getattr(tcd, "function", None)
                    if fn is not None:
                        if getattr(fn, "name", None):
                            slot["name"] = fn.name
                        if getattr(fn, "arguments", None):
                            slot["args"] += fn.arguments
        except Exception as exc:  # noqa: BLE001
            logger.error("%s stream failed: %s", self.provider, exc)
            raise LLMError(_friendly_error(self.provider, exc)) from exc

        tool_calls = [
            ToolCallResult(
                name=tool_acc[i]["name"],
                arguments=_parse_args(tool_acc[i]["args"]),
                call_id=tool_acc[i]["id"],
            )
            for i in sorted(tool_acc)
            if tool_acc[i]["name"]
        ]
        return ChatResult(content="".join(parts), tool_calls=tool_calls, raw=None)
