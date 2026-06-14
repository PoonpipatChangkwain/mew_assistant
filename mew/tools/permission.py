"""Confirm-before-run permission guard (FR-5, SECURITY-08 / -11).

Security-critical logic is isolated here (separation of concerns). A tool marked
``dangerous`` (mutates state — shell, write_file) must be approved before it runs.
A denylist blocks obviously destructive commands outright (deny by default on
abuse cases), independent of confirmation.

The denylist is built around the *actual* tooling on each platform — POSIX ``rm``
AND Windows PowerShell/cmd (``Remove-Item``, ``del``, ``rmdir``, ``Format-*`` …) —
because the shell tool runs PowerShell on Windows (the primary target).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Callable

# Single-pattern hard denies (apply to the whole command, case-insensitive).
_HARD_DENY = [
    re.compile(r":\(\)\s*\{.*\};\s*:"),                 # bash fork bomb
    re.compile(r"\bmkfs\b", re.I),                       # format filesystem (POSIX)
    re.compile(r"\bdd\b[^\n]*\bof=/dev/", re.I),        # overwrite block device
    re.compile(r">\s*/dev/sd[a-z]", re.I),              # write to raw disk
    re.compile(r"\b(shutdown|reboot|halt|poweroff)\b", re.I),
    re.compile(r"\b(Stop-Computer|Restart-Computer|Clear-Disk)\b", re.I),
    re.compile(r"\bFormat-(Volume|Disk)\b", re.I),
    re.compile(r"\bformat\s+[A-Za-z]:", re.I),          # cmd: format C:
    # -Recurse + -Force together (any order, ANY cmdlet/alias: Remove-Item, ri, rm,
    # or a piped `gci -Recurse | Remove-Item -Force`) — almost always destructive.
    re.compile(r"-Recurse\b[^\n]*-Force\b", re.I),
    re.compile(r"-Force\b[^\n]*-Recurse\b", re.I),
    re.compile(r"\b(rd|rmdir)\b[^\n]*\s/s\b", re.I),    # cmd: rmdir /S
    re.compile(r"\b(del|erase)\b[^\n]*\s/s\b", re.I),   # cmd: del /S (recursive delete)
]


class PermissionDecision(str, Enum):
    ALLOW = "allow"
    DENY = "deny"


# A prompt function takes a human-readable preview and returns True to allow.
ConfirmFn = Callable[[str], bool]


def _rm_is_recursive_force(command: str) -> bool:
    """True if a POSIX ``rm`` invocation carries BOTH recursive and force flags.

    Catches ``rm -rf``, ``rm -fr``, ``rm -Rf``, ``rm -r -f``, and the long forms
    ``--recursive --force`` in any order.
    """
    if not re.search(r"\brm\b", command, re.I):  # `rm`/`RM` is case-insensitive on PowerShell
        return False
    short = "".join(re.findall(r"(?<!\w)-([A-Za-z]+)", command)).lower()
    longs = {f.lower() for f in re.findall(r"--([A-Za-z][\w-]*)", command)}
    recursive = "r" in short or "recursive" in longs
    force = "f" in short or "force" in longs
    return recursive and force


@dataclass
class PermissionGuard:
    """Decides whether a tool invocation may proceed."""

    require_confirmation: bool = True
    confirm_fn: ConfirmFn | None = None  # injected by the CLI; None == auto-deny prompts

    def check_command(self, command: str) -> PermissionDecision:
        """Static denylist check for shell commands (runs before any confirmation)."""
        cmd = command or ""
        for pat in _HARD_DENY:
            if pat.search(cmd):
                return PermissionDecision.DENY
        if _rm_is_recursive_force(cmd):
            return PermissionDecision.DENY
        return PermissionDecision.ALLOW

    def confirm(self, preview: str, dangerous: bool) -> bool:
        """Return True if the action may proceed.

        Safe (read-only) tools auto-allow. Dangerous tools require confirmation
        when ``require_confirmation`` is set. With no confirm function available
        we fail closed (deny) rather than silently running.
        """
        if not dangerous or not self.require_confirmation:
            return True
        if self.confirm_fn is None:
            return False  # fail closed
        return bool(self.confirm_fn(preview))
