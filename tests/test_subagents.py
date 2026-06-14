"""Tests for sub-agent teams (§4): Mew spawning a read-only worker crew."""

import threading

from mew.config import Config
from mew.harness.environment import Environment
from mew.harness.types import ToolCall
from mew.llm.ollama_client import ChatResult
from mew.mechanisms.memory.factory import build_memory
from mew.scaling.subagents import (
    WorkerSpec,
    build_worker_registry,
    make_spawn_tool,
    run_team,
)
from mew.tools.builtins import build_default_registry
from mew.tools.memory_tools import make_user_memory_tools
from mew.tools.permission import PermissionGuard
from mew.tools.sandbox import Sandbox


class FakeTeamClient:
    """Thread-safe fake: echoes each worker's task back as a final (no-tool) answer."""

    def __init__(self):
        self._lock = threading.Lock()
        self.call_count = 0

    def chat(self, messages, tools=None):
        with self._lock:
            self.call_count += 1
        last_user = next(
            (m["content"] for m in reversed(messages) if m.get("role") == "user"), ""
        )
        return ChatResult(content=f"ผลของงาน: {last_user}")


def _registry(tmp_path):
    sb = Sandbox(tmp_path / "box")
    registry = build_default_registry(sb)
    memory = build_memory(Config(api_key=None, sandbox_dir=tmp_path), prefer_mem0=False)
    for tool in make_user_memory_tools(memory.user_facts):
        registry.register(tool)
    return registry, memory


def test_worker_registry_drops_dangerous_and_denied_tools(tmp_path):
    registry, _ = _registry(tmp_path)
    worker = build_worker_registry(registry)
    names = set(worker.names())
    # read-only tools survive
    assert {"now", "calc", "read_file", "list_dir"} <= names
    # mutating / recursion-enabling tools are gone
    assert "shell" not in names          # dangerous
    assert "write_file" not in names     # dangerous
    assert "edit_user_md" not in names   # deny-listed (mutates USER.md)
    assert "append_user_md" not in names


def test_run_team_returns_results_in_order(tmp_path):
    registry, memory = _registry(tmp_path)
    worker_env = Environment(build_worker_registry(registry), PermissionGuard(require_confirmation=False))
    client = FakeTeamClient()
    specs = [
        WorkerSpec(name="ตัวงบ", role="การเงิน", task="ดูงบ NVDA"),
        WorkerSpec(name="ตัวกราฟ", role="เทคนิคอล", task="ดูกราฟ NVDA"),
        WorkerSpec(name="ตัวข่าว", role="ข่าว", task="หาข่าว NVDA"),
    ]
    results = run_team(
        specs, client=client, worker_env=worker_env, user_facts=memory.user_facts,
        goal="วิเคราะห์ NVDA", parallel=True,
    )
    assert [r.name for r in results] == ["ตัวงบ", "ตัวกราฟ", "ตัวข่าว"]
    assert all(r.ok for r in results)
    assert "ดูงบ NVDA" in results[0].reply
    assert client.call_count == 3


def test_workers_do_not_pollute_long_term_memory(tmp_path):
    registry, memory = _registry(tmp_path)
    worker_env = Environment(build_worker_registry(registry), PermissionGuard(require_confirmation=False))
    run_team(
        [WorkerSpec(name="w", role="r", task="งานลับที่ไม่ควรถูกจำ")],
        client=FakeTeamClient(), worker_env=worker_env, user_facts=memory.user_facts,
        goal="g", parallel=False,
    )
    # Workers run on a _NullStore, so nothing leaks into Mew's real long-term memory.
    assert memory.store.all() == []


def test_spawn_tool_runs_and_reports(tmp_path):
    registry, memory = _registry(tmp_path)
    worker_env = Environment(build_worker_registry(registry), PermissionGuard(require_confirmation=False))
    tool = make_spawn_tool(
        client=FakeTeamClient(), worker_env=worker_env, user_facts=memory.user_facts,
    )
    assert tool.dangerous is True  # spawning a crew asks for confirmation (FR-5)

    out = tool.handler({
        "goal": "วิเคราะห์ NVDA",
        "agents": [
            {"name": "A", "role": "งบ", "task": "ดูงบ"},
            {"name": "B", "role": "ข่าว", "task": "ดูข่าว"},
        ],
    })
    assert "วิเคราะห์ NVDA" in out
    assert "A — งบ" in out and "B — ข่าว" in out


def test_spawn_tool_caps_crew_size(tmp_path):
    registry, memory = _registry(tmp_path)
    worker_env = Environment(build_worker_registry(registry), PermissionGuard(require_confirmation=False))
    tool = make_spawn_tool(
        client=FakeTeamClient(), worker_env=worker_env, user_facts=memory.user_facts,
        max_subagents=2,
    )
    out = tool.handler({
        "goal": "g",
        "agents": [{"task": f"งาน {i}"} for i in range(5)],
    })
    assert "สูงสุด 2 ตัว" in out  # trimmed with a note


def test_spawn_tool_in_main_registry_but_not_worker_registry(tmp_path):
    registry, memory = _registry(tmp_path)
    worker_reg = build_worker_registry(registry)
    registry.register(make_spawn_tool(
        client=FakeTeamClient(), worker_env=Environment(worker_reg, PermissionGuard(require_confirmation=False)),
        user_facts=memory.user_facts,
    ))
    # Top-level Mew has it; a worker never sees it (no recursive spawning).
    assert registry.has("spawn_subagents")
    assert not worker_reg.has("spawn_subagents")


def test_worker_env_cannot_execute_spawn(tmp_path):
    """Defense in depth: even a hand-crafted spawn call fails on a worker env."""
    registry, memory = _registry(tmp_path)
    worker_reg = build_worker_registry(registry)
    registry.register(make_spawn_tool(
        client=FakeTeamClient(), worker_env=Environment(worker_reg, PermissionGuard(require_confirmation=False)),
        user_facts=memory.user_facts,
    ))
    worker_env = Environment(worker_reg, PermissionGuard(require_confirmation=False))
    obs = worker_env.execute(ToolCall(name="spawn_subagents", arguments={"goal": "x", "agents": []}))
    assert obs.ok is False
    assert obs.error == "tool_not_found"
