"""USER.md self-memory tools — let Mew actually maintain its long-term facts file.

This is the write side of FR-4 that was previously missing: ``UserFacts`` could
read/edit the file, but nothing exposed those edits to the model, so Mew would
*claim* to save a fact without anything happening. These tools close that gap,
modelled on Claude Code's memory editing:

- ``edit_user_md(old, new)`` — exact find-and-replace, like Claude Code's Edit.
  The model already sees the current USER.md verbatim in its context block, so
  it can match exact text (that injected context *is* the "read before edit").
- ``append_user_md(note)`` — append a fresh note when there's nothing to replace.

Both are scoped to a single fixed file (USER.md) — the model never supplies a
path — so the blast radius is one known memory file. That's why they're marked
``dangerous=False``: maintaining one's own memory shouldn't nag the user with a
confirmation on every fact, matching how a personal assistant is expected to feel.
"""

from __future__ import annotations

from typing import Any

from ..mechanisms.memory.user_facts import UserFacts
from .registry import Tool, ToolError, tool_spec


def make_user_memory_tools(user_facts: UserFacts) -> list[Tool]:
    """Build the USER.md editing tools bound to a specific ``UserFacts``."""

    def edit_user_md(args: dict[str, Any]) -> str:
        old = args.get("old", "")
        new = args.get("new", "")
        if not isinstance(old, str) or not isinstance(new, str):
            raise ToolError("old และ new ต้องเป็นข้อความ")
        if not old.strip():
            raise ToolError(
                "ต้องระบุ 'old' (ข้อความเดิมที่จะแทนที่) — "
                "ถ้าจะเพิ่มข้อมูลใหม่ที่ยังไม่มีในไฟล์ ให้ใช้ append_user_md แทน"
            )
        current = user_facts.read()
        count = current.count(old)
        if count == 0:
            raise ToolError(
                "ไม่พบข้อความที่จะแก้ใน USER.md (ต้องตรงเป๊ะ รวมการเว้นวรรคและขีด -). "
                "เนื้อหาปัจจุบันคือ:\n---\n" + current.rstrip() + "\n---"
            )
        if count > 1:
            raise ToolError(
                f"ข้อความนี้พบ {count} ที่ใน USER.md เลยไม่ชัดว่าจะแก้ตรงไหน — "
                "ช่วยใส่ 'old' ให้ยาว/เจาะจงกว่านี้"
            )
        if not user_facts.overwrite(current.replace(old, new, 1)):
            raise ToolError("เขียน USER.md ไม่สำเร็จ")
        return "อัปเดต USER.md เรียบร้อย ✨"

    def append_user_md(args: dict[str, Any]) -> str:
        note = args.get("note", "")
        if not isinstance(note, str) or not note.strip():
            raise ToolError("ต้องระบุ 'note' ที่จะบันทึก")
        if not user_facts.append_note(note.strip()):
            raise ToolError("บันทึกโน้ตลง USER.md ไม่สำเร็จ")
        return "บันทึกลง USER.md แล้ว ✨"

    return [
        Tool(
            name="edit_user_md",
            description=(
                "แก้ไขไฟล์ความจำระยะยาว USER.md แบบแทนที่ข้อความเป๊ะๆ "
                "(เหมือน Edit ของ Claude Code). ใช้เติมค่าในฟิลด์หรือแก้ข้อมูลที่เปลี่ยนไป "
                "เช่น old='- ชื่อ:' new='- ชื่อ: มอธ'. 'old' ต้องตรงกับที่เห็นในบริบท USER.md เป๊ะ"
            ),
            parameters=tool_spec(
                "edit_user_md", "edit USER.md by exact replacement",
                properties={
                    "old": {"type": "string", "description": "ข้อความเดิมในไฟล์ (ต้องตรงเป๊ะ และไม่ซ้ำ)"},
                    "new": {"type": "string", "description": "ข้อความใหม่ที่จะแทนที่"},
                },
                required=["old", "new"],
            ),
            handler=edit_user_md,
            dangerous=False,
        ),
        Tool(
            name="append_user_md",
            description=(
                "เพิ่มโน้ตใหม่ต่อท้าย USER.md (ใต้ '## บันทึกอื่นๆ'). "
                "ใช้เมื่อเป็นข้อมูลใหม่ที่ยังไม่มีฟิลด์ให้แก้"
            ),
            parameters=tool_spec(
                "append_user_md", "append a note to USER.md",
                properties={
                    "note": {"type": "string", "description": "ข้อความที่จะบันทึกเพิ่ม"},
                },
                required=["note"],
            ),
            handler=append_user_md,
            dangerous=False,
        ),
    ]
