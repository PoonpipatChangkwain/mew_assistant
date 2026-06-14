"""USER.md — a mostly-static facts file Mew maintains (FR-4, Q3).

This is the slow-moving record of who the user is. Mew reads it every turn for
context and updates it when a durable fact changes. It is plain Markdown so the
user can read/edit it directly.
"""

from __future__ import annotations

from pathlib import Path

from ...logging_setup import get_logger

logger = get_logger()

_DEFAULT_TEMPLATE = """\
# USER.md — ข้อมูลผู้ใช้ที่มิวจำไว้

> ไฟล์นี้คือ "ความจริงระยะยาว" เกี่ยวกับพี่ มิวจะอ่านทุกครั้งและคอยอัปเดตเมื่อมีอะไรเปลี่ยน
> พี่แก้ไขเองได้ตามสบาย

## ข้อมูลพื้นฐาน
- ชื่อ:
- สิ่งที่ชอบ:
- สิ่งที่ไม่ชอบ:

## ความชอบในการทำงาน
- ภาษา: ไทยเป็นหลัก

## บันทึกอื่นๆ
"""


class UserFacts:
    """Read/update the USER.md facts file."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._ensure()

    def _ensure(self) -> None:
        if self.path.exists():
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(_DEFAULT_TEMPLATE, encoding="utf-8")
        except OSError as exc:
            logger.warning("Could not create USER.md: %s", exc)

    def read(self) -> str:
        try:
            return self.path.read_text(encoding="utf-8")
        except OSError as exc:
            logger.warning("Could not read USER.md: %s", exc)
            return ""

    def append_note(self, note: str) -> bool:
        """Append a dated-free note under '## บันทึกอื่นๆ'. Returns success."""
        note = (note or "").strip()
        if not note:
            return False
        try:
            current = self.read()
            updated = current.rstrip() + f"\n- {note}\n"
            self.path.write_text(updated, encoding="utf-8")
            return True
        except OSError as exc:
            logger.warning("Could not update USER.md: %s", exc)
            return False

    def overwrite(self, content: str) -> bool:
        """Replace the whole file (used when Mew rewrites the facts)."""
        try:
            self.path.write_text(content, encoding="utf-8")
            return True
        except OSError as exc:
            logger.warning("Could not overwrite USER.md: %s", exc)
            return False
