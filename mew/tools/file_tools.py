"""Sandboxed file tools: read_file, write_file, list_dir (FR-4, Q2=B).

All paths go through the :class:`Sandbox` jail (SECURITY-05). ``write_file`` is
marked dangerous (requires confirmation, FR-5). Reads have a size cap so a huge
file can't blow up the context or memory (fail-safe bounds).
"""

from __future__ import annotations

from typing import Any

from .registry import Tool, ToolError, tool_spec
from .sandbox import Sandbox, SandboxViolation

_MAX_READ_BYTES = 256 * 1024  # 256 KB cap on a single read


def make_file_tools(sandbox: Sandbox) -> list[Tool]:
    """Build file tools bound to a specific sandbox instance."""

    def read_file(args: dict[str, Any]) -> str:
        path = args.get("path", "")
        try:
            resolved = sandbox.resolve(path)
        except SandboxViolation as exc:
            raise ToolError(str(exc)) from exc
        if not resolved.exists():
            raise ToolError(f"ไม่พบไฟล์: {sandbox.relative(resolved)}")
        if not resolved.is_file():
            raise ToolError(f"'{sandbox.relative(resolved)}' ไม่ใช่ไฟล์")
        data = resolved.read_bytes()[:_MAX_READ_BYTES]
        text = data.decode("utf-8", errors="replace")
        suffix = "\n…(ตัดเพราะไฟล์ใหญ่)" if resolved.stat().st_size > _MAX_READ_BYTES else ""
        return f"# {sandbox.relative(resolved)}\n{text}{suffix}"

    def write_file(args: dict[str, Any]) -> str:
        path = args.get("path", "")
        content = args.get("content", "")
        if not isinstance(content, str):
            raise ToolError("content ต้องเป็นข้อความ")
        try:
            resolved = sandbox.resolve(path)
        except SandboxViolation as exc:
            raise ToolError(str(exc)) from exc
        resolved.parent.mkdir(parents=True, exist_ok=True)
        resolved.write_text(content, encoding="utf-8")
        return f"เขียนไฟล์แล้ว: {sandbox.relative(resolved)} ({len(content)} ตัวอักษร)"

    def list_dir(args: dict[str, Any]) -> str:
        path = args.get("path", ".")
        try:
            resolved = sandbox.resolve(path)
        except SandboxViolation as exc:
            raise ToolError(str(exc)) from exc
        if not resolved.exists():
            raise ToolError(f"ไม่พบโฟลเดอร์: {sandbox.relative(resolved)}")
        if not resolved.is_dir():
            raise ToolError(f"'{sandbox.relative(resolved)}' ไม่ใช่โฟลเดอร์")
        entries = sorted(resolved.iterdir(), key=lambda p: (p.is_file(), p.name))
        if not entries:
            return f"(ว่าง) {sandbox.relative(resolved)}"
        lines = [("📁 " if p.is_dir() else "📄 ") + p.name for p in entries]
        return f"# {sandbox.relative(resolved)}\n" + "\n".join(lines)

    return [
        Tool(
            name="read_file",
            description="อ่านเนื้อหาไฟล์ภายใน sandbox",
            parameters=tool_spec(
                "read_file", "read a file",
                properties={"path": {"type": "string", "description": "path ของไฟล์ใน sandbox"}},
                required=["path"],
            ),
            handler=read_file,
            dangerous=False,
        ),
        Tool(
            name="write_file",
            description="เขียน/สร้างไฟล์ภายใน sandbox (จะขออนุญาตก่อน)",
            parameters=tool_spec(
                "write_file", "write a file",
                properties={
                    "path": {"type": "string", "description": "path ของไฟล์ใน sandbox"},
                    "content": {"type": "string", "description": "เนื้อหาที่จะเขียน"},
                },
                required=["path", "content"],
            ),
            handler=write_file,
            dangerous=True,
            preview_fn=lambda a: (
                f"เขียนไฟล์ '{a.get('path')}' "
                f"({len(str(a.get('content', '')))} ตัวอักษร)"
            ),
        ),
        Tool(
            name="list_dir",
            description="แสดงรายการไฟล์/โฟลเดอร์ภายใน sandbox",
            parameters=tool_spec(
                "list_dir", "list a directory",
                properties={"path": {"type": "string", "description": "path โฟลเดอร์ (ค่าเริ่มต้น '.')"}},
            ),
            handler=list_dir,
            dangerous=False,
        ),
    ]
