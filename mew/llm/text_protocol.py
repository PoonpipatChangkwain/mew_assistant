"""Text-protocol tool calling (DD-4).

Small local models (gemma, typhoon, …) ship chat templates that llama.cpp can't
build a tool-call parser for — passing ``tools=`` makes ``llama-server`` exit 500
("unknown test 'tool_calls'"). Instead of dropping tools entirely (degrading Mew
to a plain chatbot), we fall back to a **text protocol**: describe the tools in
the prompt, ask the model to answer with a small JSON object when it wants a
tool, and parse that JSON back into the same shape native tool-calling produces.

This module is pure (no I/O, no client): :func:`build_tool_instructions` renders
the prompt, :func:`parse_response` extracts tool calls from the model's text, and
:func:`to_text_protocol_messages` rewrites a native tool-calling transcript
(messages carrying ``tool_calls`` / ``role: "tool"``) into plain alternating text
so a model without a tool template can still render the history.
"""

from __future__ import annotations

import json
import re
from typing import Any

# A parsed tool call as a plain dict: {"name": str, "arguments": dict}.
# The client maps these onto its ToolCallResult to avoid a circular import.
ParsedCall = dict[str, Any]

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


# -- prompt rendering ----------------------------------------------------------
def build_tool_instructions(tool_specs: list[dict[str, Any]]) -> str:
    """Render an instruction block describing the tools and the JSON protocol."""
    lines = [
        "คุณมีเครื่องมือ (tools) ให้ใช้งานได้ ตามรายการด้านล่าง",
        "",
        "วิธีเรียกเครื่องมือ: ตอบกลับด้วย JSON **อย่างเดียว** (ห้ามมีข้อความอื่นปน) รูปแบบ:",
        '{"tool": "ชื่อเครื่องมือ", "arguments": { ...อาร์กิวเมนต์... }}',
        "ถ้าต้องเรียกหลายเครื่องมือพร้อมกัน ใช้เป็น array ของออบเจกต์แบบเดียวกัน",
        "",
        "เมื่อจะตอบผู้ใช้ตามปกติ (ไม่ใช้เครื่องมือ) ให้พิมพ์ข้อความธรรมดา ห้ามใส่ JSON",
        "หลังได้ผลลัพธ์จากเครื่องมือกลับมาแล้ว ให้สรุปเป็นข้อความปกติให้ผู้ใช้",
        "",
        "เครื่องมือที่ใช้ได้:",
    ]
    for spec in tool_specs:
        fn = spec.get("function", spec)
        name = fn.get("name", "")
        desc = fn.get("description", "")
        lines.append(f"- {name}: {desc}")
        params = (fn.get("parameters") or {}).get("properties") or {}
        required = set((fn.get("parameters") or {}).get("required") or [])
        for arg, schema in params.items():
            typ = schema.get("type", "any") if isinstance(schema, dict) else "any"
            flag = "จำเป็น" if arg in required else "ไม่บังคับ"
            adesc = schema.get("description", "") if isinstance(schema, dict) else ""
            tail = f" — {adesc}" if adesc else ""
            lines.append(f"    • {arg} ({typ}, {flag}){tail}")
    return "\n".join(lines)


# -- response parsing ----------------------------------------------------------
def parse_response(content: str) -> tuple[str, list[ParsedCall]]:
    """Split model text into (plain_text, tool_calls).

    Tolerant of the ways small models wrap JSON: fenced ```json blocks, or a bare
    object/array embedded in prose. Returns the text with the tool-call JSON
    removed and the parsed calls; if nothing parses as a call, returns the
    original content unchanged with an empty list.
    """
    if not content:
        return "", []

    # 1) Prefer fenced code blocks — the most common wrapping.
    for block in _FENCE_RE.findall(content):
        calls = _calls_from_json_text(block.strip())
        if calls:
            text = _FENCE_RE.sub("", content).strip()
            return text, calls

    # 2) Otherwise scan for a balanced {...} or [...] that parses to calls. Try
    #    whichever bracket appears first so an array isn't mistaken for its first
    #    inner object.
    pairs = [("{", "}"), ("[", "]")]
    pairs.sort(key=lambda p: content.find(p[0]) if p[0] in content else len(content))
    for open_ch, close_ch in pairs:
        span = _balanced_span(content, open_ch, close_ch)
        if span:
            calls = _calls_from_json_text(content[span[0]:span[1]])
            if calls:
                text = (content[:span[0]] + content[span[1]:]).strip()
                return text, calls

    return content, []


def _calls_from_json_text(text: str) -> list[ParsedCall]:
    """Parse a JSON string into a list of tool calls (empty if it isn't one)."""
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return []
    items = data if isinstance(data, list) else [data]
    calls: list[ParsedCall] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = item.get("tool") or item.get("name") or item.get("function")
        if isinstance(name, dict):  # {"function": {"name": ...}}
            name = name.get("name")
        if not isinstance(name, str) or not name:
            continue
        args = item.get("arguments")
        if args is None:
            args = item.get("args") or item.get("parameters") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except (json.JSONDecodeError, ValueError):
                args = {"_raw": args}
        if not isinstance(args, dict):
            args = {"_value": args}
        calls.append({"name": name, "arguments": args})
    return calls


def _balanced_span(text: str, open_ch: str, close_ch: str) -> tuple[int, int] | None:
    """Return (start, end) of the first balanced bracket pair, respecting strings."""
    start = text.find(open_ch)
    if start == -1:
        return None
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return (start, i + 1)
    return None


# -- transcript rewriting ------------------------------------------------------
def to_text_protocol_messages(
    messages: list[dict[str, Any]], tool_specs: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Rewrite a native tool-calling transcript into plain alternating text.

    - the system message gets the tool instructions appended (or one is inserted),
    - assistant messages carrying ``tool_calls`` become assistant text echoing the
      call as protocol JSON (so the model sees its own prior action),
    - ``role: "tool"`` observations become user text,
    - consecutive same-role messages are merged so strict-alternation templates
      (e.g. gemma) don't choke.
    """
    instructions = build_tool_instructions(tool_specs)
    out: list[dict[str, Any]] = []
    injected = False
    for msg in messages:
        role = msg.get("role")
        if role == "system":
            content = msg.get("content", "") or ""
            out.append({"role": "system", "content": f"{content}\n\n{instructions}".strip()})
            injected = True
        elif role == "assistant" and msg.get("tool_calls"):
            calls = [
                {
                    "tool": tc.get("function", {}).get("name", ""),
                    "arguments": tc.get("function", {}).get("arguments", {}),
                }
                for tc in msg["tool_calls"]
            ]
            payload = calls[0] if len(calls) == 1 else calls
            rendered = json.dumps(payload, ensure_ascii=False)
            base = (msg.get("content") or "").strip()
            text = f"{base}\n{rendered}" if base else rendered
            out.append({"role": "assistant", "content": text})
        elif role == "tool":
            name = msg.get("name", "")
            body = msg.get("content", "") or ""
            out.append({"role": "user", "content": f"[ผลลัพธ์จากเครื่องมือ {name}]\n{body}"})
        else:
            out.append({"role": role, "content": msg.get("content", "") or ""})

    if not injected:
        out.insert(0, {"role": "system", "content": instructions})
    return _merge_consecutive(out)


def _merge_consecutive(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge adjacent messages with the same role (join their content)."""
    merged: list[dict[str, Any]] = []
    for msg in messages:
        if merged and merged[-1]["role"] == msg["role"]:
            merged[-1]["content"] = f"{merged[-1]['content']}\n\n{msg['content']}".strip()
        else:
            merged.append(dict(msg))
    return merged
