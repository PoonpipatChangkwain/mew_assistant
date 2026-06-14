"""Filesystem sandbox — a path jail (FR-6, SECURITY-05).

All file/shell tools resolve user-supplied paths through :class:`Sandbox`, which
guarantees the resolved path stays inside the sandbox root. Path traversal
(``..``) and absolute escapes are rejected (fail closed).
"""

from __future__ import annotations

from pathlib import Path


class SandboxViolation(Exception):
    """Raised when a path would resolve outside the sandbox root."""


class Sandbox:
    """A confined directory that tools are restricted to."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, user_path: str | Path) -> Path:
        """Resolve ``user_path`` relative to the sandbox; reject any escape."""
        if user_path is None or str(user_path).strip() == "":
            raise SandboxViolation("ต้องระบุ path นะพี่")

        candidate = Path(user_path)
        # Treat absolute inputs as relative to the sandbox root, not the real FS root.
        if candidate.is_absolute():
            candidate = Path(*candidate.parts[1:]) if len(candidate.parts) > 1 else Path()

        resolved = (self.root / candidate).resolve()
        if resolved != self.root and self.root not in resolved.parents:
            raise SandboxViolation(
                f"path '{user_path}' อยู่นอก sandbox — ไม่อนุญาตให้เข้าถึง"
            )
        return resolved

    def relative(self, path: Path) -> str:
        """Display a path relative to the sandbox root (for safe, tidy output)."""
        try:
            return str(path.resolve().relative_to(self.root))
        except ValueError:
            return str(path)

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"Sandbox(root={self.root!r})"
