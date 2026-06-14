"""Shell execution tool (FR-4, Q2=A) — runs inside the sandbox, with a timeout.

Marked ``dangerous`` so it always goes through the permission guard (FR-5). The
command runs with the sandbox as its working directory, has a wall-clock timeout,
and its output is size-capped (fail-safe bounds, SECURITY-15).
"""

from __future__ import annotations

import subprocess
import sys
from typing import Any

from .registry import Tool, ToolError, tool_spec
from .sandbox import Sandbox

_TIMEOUT_SECONDS = 60
_MAX_OUTPUT_CHARS = 16 * 1024


def make_shell_tool(sandbox: Sandbox) -> Tool:
    """Build the shell tool bound to a sandbox working directory."""

    def run_shell(args: dict[str, Any]) -> str:
        command = str(args.get("command", "")).strip()
        if not command:
            raise ToolError("ต้องใส่คำสั่งนะพี่")

        # On Windows prefer PowerShell; elsewhere use the default shell.
        if sys.platform == "win32":
            argv = ["powershell", "-NoProfile", "-NonInteractive", "-Command", command]
            shell = False
        else:
            argv = command
            shell = True

        try:
            proc = subprocess.run(
                argv,
                shell=shell,
                cwd=str(sandbox.root),
                capture_output=True,
                text=True,
                timeout=_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as exc:
            raise ToolError(f"คำสั่งรันนานเกิน {_TIMEOUT_SECONDS} วินาที — ยกเลิก") from exc
        except OSError as exc:
            raise ToolError(f"รันคำสั่งไม่สำเร็จ: {exc}") from exc

        out = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
        out = out.strip()
        if len(out) > _MAX_OUTPUT_CHARS:
            out = out[:_MAX_OUTPUT_CHARS] + "\n…(ตัดเอาต์พุต)"
        status = "✅ exit 0" if proc.returncode == 0 else f"⚠️ exit {proc.returncode}"
        return f"{status}\n{out}" if out else status

    return Tool(
        name="shell",
        description=(
            "รันคำสั่งเชลล์ (PowerShell บน Windows) ภายในโฟลเดอร์ sandbox "
            "ใช้สำหรับงานที่ต้องลงมือทำจริง เช่น ดูไฟล์ รันสคริปต์ (จะขออนุญาตก่อน)"
        ),
        parameters=tool_spec(
            "shell", "run a shell command",
            properties={"command": {"type": "string", "description": "คำสั่งที่จะรัน"}},
            required=["command"],
        ),
        handler=run_shell,
        dangerous=True,
        preview_fn=lambda a: f"รันคำสั่ง: {a.get('command')}",
    )
