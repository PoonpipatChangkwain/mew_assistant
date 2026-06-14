"""Tests for the sandbox jail and permission guard (security-critical)."""

import pytest

from mew.tools.permission import PermissionDecision, PermissionGuard
from mew.tools.sandbox import Sandbox, SandboxViolation


def test_sandbox_resolves_inside(tmp_path):
    sb = Sandbox(tmp_path / "box")
    resolved = sb.resolve("notes/todo.txt")
    assert sb.root in resolved.parents


def test_sandbox_blocks_traversal(tmp_path):
    sb = Sandbox(tmp_path / "box")
    with pytest.raises(SandboxViolation):
        sb.resolve("../../etc/passwd")


def test_sandbox_blocks_absolute_escape(tmp_path):
    sb = Sandbox(tmp_path / "box")
    # An absolute-style path must never resolve outside the sandbox: it is either
    # re-rooted inside, or rejected outright. Both outcomes are safe.
    try:
        resolved = sb.resolve("/etc/passwd")
        assert sb.root == resolved or sb.root in resolved.parents
    except SandboxViolation:
        pass  # rejected — also safe


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf /",
        "rm -fr /home/user",
        "rm -Rf /var",
        "rm -r -f /data",
        "rm --recursive --force /srv",
        "Remove-Item -Recurse -Force C:\\Windows",
        "Remove-Item -Force -Recurse C:\\Users\\me",
        "del /S /Q C:\\",
        "rmdir /S /Q C:\\Users",
        "RM -RF /",                                  # uppercase alias (PowerShell)
        "ri -Recurse -Force C:\\Windows",            # Remove-Item alias `ri`
        "Get-ChildItem -Recurse | Remove-Item -Force",  # piped recurse+force
        "Stop-Computer",
        "Restart-Computer -Force",
        "Format-Volume -DriveLetter D",
        "format C:",
        "shutdown /s /t 0",
        "mkfs.ext4 /dev/sda1",
        "dd if=/dev/zero of=/dev/sda",
        ":(){ :|:& };:",
    ],
)
def test_denylist_blocks_destructive(command):
    assert PermissionGuard().check_command(command) is PermissionDecision.DENY


@pytest.mark.parametrize(
    "command",
    [
        "echo hello",
        "ls -la",
        "Get-ChildItem",
        "python script.py",
        "rm notes.txt",          # delete a single file (not recursive+force)
        "rm -f notes.txt",       # force but not recursive
        "Remove-Item temp.txt",  # no -Recurse -Force
    ],
)
def test_denylist_allows_safe(command):
    assert PermissionGuard().check_command(command) is PermissionDecision.ALLOW


def test_confirm_fails_closed_without_fn():
    guard = PermissionGuard(require_confirmation=True, confirm_fn=None)
    # Dangerous + no way to confirm → deny (fail closed).
    assert guard.confirm("rm something", dangerous=True) is False
    # Safe tools always allowed.
    assert guard.confirm("read file", dangerous=False) is True


def test_confirm_respects_fn():
    guard = PermissionGuard(require_confirmation=True, confirm_fn=lambda _: True)
    assert guard.confirm("write file", dangerous=True) is True
