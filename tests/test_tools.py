"""Tests for tools and the registry."""

import pytest

from mew.tools.builtins import build_default_registry
from mew.tools.registry import ToolError
from mew.tools.sandbox import Sandbox
from mew.tools.util_tools import CALC_TOOL, NOW_TOOL


def test_calc_basic():
    assert "= 14" in CALC_TOOL.handler({"expression": "2 * (3 + 4)"})


def test_calc_rejects_code():
    with pytest.raises(ToolError):
        CALC_TOOL.handler({"expression": "__import__('os').system('echo hi')"})


def test_now_returns_string():
    out = NOW_TOOL.handler({})
    assert isinstance(out, str) and len(out) > 0


def test_registry_has_all_tools(tmp_path):
    reg = build_default_registry(Sandbox(tmp_path / "box"))
    for name in ["now", "calc", "read_file", "write_file", "list_dir", "shell"]:
        assert reg.has(name)
    specs = reg.specs()
    assert all(s["type"] == "function" for s in specs)


def test_file_write_then_read(tmp_path):
    sb = Sandbox(tmp_path / "box")
    reg = build_default_registry(sb)
    write = reg.get("write_file")
    read = reg.get("read_file")
    assert write is not None and read is not None
    write.handler({"path": "hello.txt", "content": "สวัสดีมิว"})
    out = read.handler({"path": "hello.txt"})
    assert "สวัสดีมิว" in out


def test_write_file_is_dangerous(tmp_path):
    reg = build_default_registry(Sandbox(tmp_path / "box"))
    assert reg.get("write_file").dangerous is True
    assert reg.get("read_file").dangerous is False
    assert reg.get("shell").dangerous is True
