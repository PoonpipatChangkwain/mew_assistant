"""Sub-agent teams — let Mew spawn a bounded crew of focused workers (§4).

This is the multi-agent payoff of the §4 scaffold: instead of doing everything in
one head, Mew can split a goal into sub-tasks ("วิเคราะห์ NVDA" → งบการเงิน / กราฟ
เทคนิคอล / ข่าว+sentiment), hand each to a throwaway :class:`WorkerAgent`, run the
crew, and get one merged report back to synthesize from.

Safety (mirrors the security model in CLAUDE.md — fail closed):
- **Workers are read-only.** They run on a *restricted* Environment that exposes
  only non-mutating tools (now/calc/read_file/list_dir). They can't ``shell``,
  ``write_file``, touch USER.md, or — crucially — spawn more sub-agents. That kills
  three failure modes at once: recursive fork-bombs, several worker threads racing
  to pop the same confirmation prompt, and concurrent writes clobbering each other.
- **Workers don't persist memory.** They get a :class:`_NullStore` so a transient
  sub-task never pollutes Mew's long-term memory; they still *read* USER.md so they
  stay personalised.
- Workers run with no trace store of their own (the shared ``TraceStore`` counter
  isn't thread-safe); the whole team's report is captured in the parent turn's trace
  as the ``spawn_subagents`` observation.

The crew runs in a bounded thread pool — "ช่วยกัน" means concurrently — but the
result list preserves the order the model asked for, and a worker that blows up
becomes a failed result rather than taking the team down (Environment philosophy:
never raise across the boundary).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any

from ..harness.environment import Environment
from ..logging_setup import get_logger
from ..mechanisms.agent import Agent
from ..mechanisms.memory.factory import MemoryBundle
from ..mechanisms.memory.user_facts import UserFacts
from ..tools.registry import Tool, ToolError, ToolRegistry, tool_spec

logger = get_logger()

# Tools a worker must never have, regardless of their ``dangerous`` flag:
# spawning (recursion) and the USER.md writers (they mutate but are dangerous=False).
_WORKER_TOOL_DENY = {"spawn_subagents", "edit_user_md", "append_user_md"}

# Hard ceilings so a single prompt can't fan out unboundedly.
DEFAULT_MAX_SUBAGENTS = 5
DEFAULT_WORKER_STEPS = 6


# -- memory: a no-op long-term store so workers never write back ----------------
class _NullStore:
    """A long-term store that remembers nothing — for throwaway worker agents."""

    backend = "none (sub-agent)"

    def remember(self, text: str, kind: str = "fact") -> None:  # noqa: D401 - no-op
        return None

    def recall(self, query: str, limit: int = 5) -> list[str]:
        return []

    def all(self) -> list[str]:
        return []


def _worker_memory(user_facts: UserFacts) -> MemoryBundle:
    """A memory bundle that reads USER.md (personalisation) but persists nothing."""
    return MemoryBundle(store=_NullStore(), user_facts=user_facts)


# -- the focused worker persona -------------------------------------------------
def worker_system_prompt(
    name: str, role: str, goal: str, shared_context: str | None, mem_context: str | None
) -> str:
    """System prompt for one worker: focused, Thai-first, scoped to its sub-task."""
    parts = [
        f'คุณคือ "{name}" — sub-agent ที่ "มิว" สร้างขึ้นเพื่อช่วยทำงานเฉพาะส่วนหนึ่ง',
        f"บทบาทของคุณ: {role}",
        f"เป้าหมายรวมของทีม: {goal}",
        "",
        "หลักการทำงาน:",
        "- โฟกัสเฉพาะงานที่ได้รับมอบหมาย กระชับ ตรงประเด็น ตอบเป็นภาษาไทย",
        "- คุณมีเครื่องมือ 'อ่านอย่างเดียว' (now, calc, read_file, list_dir) ใช้เมื่อจำเป็น "
        "ห้ามแต่งผลลัพธ์ของเครื่องมือขึ้นเอง ต้องใช้ผลจริง",
        "- คุณสร้าง sub-agent เพิ่มไม่ได้ และแก้ไฟล์/รันคำสั่งที่กระทบระบบไม่ได้",
        "- ส่งมอบผลเป็น 'บทสรุปของส่วนคุณ' ที่พร้อมให้มิวนำไปรวมกับงานของ agent ตัวอื่นได้ทันที "
        "ถ้าไม่มั่นใจหรือข้อมูลไม่พอ ให้บอกตรงๆ อย่าเดา",
    ]
    if shared_context:
        parts += ["", "ข้อมูลร่วมจากมิว:", shared_context.strip()]
    if mem_context:
        parts += ["", "--- ข้อมูลบริบทเพิ่มเติม ---", mem_context.strip()]
    return "\n".join(parts)


class WorkerAgent(Agent):
    """An :class:`Agent` wearing a focused worker persona instead of Mew's."""

    def __init__(self, *args: Any, name: str, role: str, goal: str,
                 shared_context: str | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.name = name
        self.role = role
        self.goal = goal
        self.shared_context = shared_context

    def _system_message(self, user_text: str) -> dict[str, Any]:
        mem_context = self.memory.build_context(user_text)
        content = worker_system_prompt(
            self.name, self.role, self.goal, self.shared_context, mem_context or None
        )
        return {"role": "system", "content": content}


# -- specs + results ------------------------------------------------------------
@dataclass
class WorkerSpec:
    """One worker the model asked to spawn."""

    name: str
    role: str
    task: str


@dataclass
class SubAgentResult:
    """What one worker produced (never raises out of the team — failures land here)."""

    name: str
    role: str
    reply: str
    ok: bool = True
    steps: int = 0


# -- restricted environment for workers ----------------------------------------
def build_worker_registry(source: ToolRegistry) -> ToolRegistry:
    """Copy only the safe, read-only tools from ``source`` into a fresh registry.

    Excludes every ``dangerous`` tool (shell, write_file) plus the explicit deny
    set (spawn + USER.md writers). New read-only tools are picked up automatically.
    """
    registry = ToolRegistry()
    for tool_name in source.names():
        tool = source.get(tool_name)
        if tool is None or tool.dangerous or tool.name in _WORKER_TOOL_DENY:
            continue
        registry.register(tool)
    return registry


# -- the crew runner ------------------------------------------------------------
def run_team(
    specs: list[WorkerSpec],
    *,
    client: Any,
    worker_env: Environment,
    user_facts: UserFacts,
    goal: str,
    shared_context: str | None = None,
    worker_steps: int = DEFAULT_WORKER_STEPS,
    parallel: bool = True,
) -> list[SubAgentResult]:
    """Run each spec on its own throwaway worker; return results in input order."""

    def _run_one(spec: WorkerSpec) -> SubAgentResult:
        try:
            agent = WorkerAgent(
                client,
                worker_env,
                _worker_memory(user_facts),
                max_steps=worker_steps,
                trace_store=None,
                name=spec.name,
                role=spec.role,
                goal=goal,
                shared_context=shared_context,
            )
            turn = agent.run_turn(spec.task)
            return SubAgentResult(
                name=spec.name, role=spec.role, reply=turn.reply, ok=True, steps=len(turn.steps)
            )
        except Exception as exc:  # noqa: BLE001 - boundary: a worker must not kill the team
            logger.exception("Sub-agent %s failed", spec.name)
            return SubAgentResult(
                name=spec.name, role=spec.role,
                reply=f"(ทำงานไม่สำเร็จ: {type(exc).__name__})", ok=False,
            )

    if not parallel or len(specs) <= 1:
        return [_run_one(s) for s in specs]

    results: list[SubAgentResult | None] = [None] * len(specs)
    max_workers = min(len(specs), 4)
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="mew-sub") as pool:
        futures = {pool.submit(_run_one, spec): i for i, spec in enumerate(specs)}
        for fut in as_completed(futures):
            results[futures[fut]] = fut.result()
    return [r for r in results if r is not None]


def format_team_report(goal: str, results: list[SubAgentResult]) -> str:
    """Render the crew's output as one observation for Mew to synthesize from."""
    header = f"ทีม sub-agent ทำงานเสร็จแล้ว (เป้าหมาย: {goal}) — {len(results)} ตัว"
    blocks = [header, ""]
    for i, r in enumerate(results, 1):
        status = "" if r.ok else " ⚠️ (ไม่สำเร็จ)"
        blocks.append(f"[{i}] {r.name} — {r.role}{status}")
        blocks.append(r.reply.strip() or "(ไม่มีผลลัพธ์)")
        blocks.append("")
    blocks.append("— รวบรวมผลของทุกตัวข้างบนแล้วสรุปให้พี่แบบกระชับ ชี้ประเด็นสำคัญและข้อสรุป")
    return "\n".join(blocks).strip()


# -- the tool Mew calls ---------------------------------------------------------
def _parse_specs(raw: Any, max_subagents: int) -> tuple[list[WorkerSpec], str | None]:
    """Validate the ``agents`` argument into WorkerSpecs (+ an optional trim note)."""
    if not isinstance(raw, list) or not raw:
        raise ToolError("ต้องระบุ 'agents' เป็นรายการของ sub-agent อย่างน้อย 1 ตัว")

    note = None
    if len(raw) > max_subagents:
        note = f"(ขอได้สูงสุด {max_subagents} ตัว — ใช้ {max_subagents} ตัวแรก)"
        raw = raw[:max_subagents]

    specs: list[WorkerSpec] = []
    for i, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise ToolError("แต่ละ sub-agent ต้องเป็นอ็อบเจกต์ {name, role, task}")
        task = str(item.get("task", "")).strip()
        if not task:
            raise ToolError(f"sub-agent ตัวที่ {i} ยังไม่มี 'task' (งานที่ต้องทำ)")
        name = str(item.get("name", "")).strip() or f"agent-{i}"
        role = str(item.get("role", "")).strip() or "ผู้ช่วยวิเคราะห์"
        specs.append(WorkerSpec(name=name, role=role, task=task))
    return specs, note


def make_spawn_tool(
    *,
    client: Any,
    worker_env: Environment,
    user_facts: UserFacts,
    max_subagents: int = DEFAULT_MAX_SUBAGENTS,
    worker_steps: int = DEFAULT_WORKER_STEPS,
    parallel: bool = True,
) -> Tool:
    """Build the ``spawn_subagents`` tool, bound to a shared client + worker env."""

    def handler(args: dict[str, Any]) -> str:
        goal = str(args.get("goal", "")).strip()
        if not goal:
            raise ToolError("ต้องระบุ 'goal' (เป้าหมายรวมของทีม)")
        shared_context = str(args.get("context", "")).strip() or None
        specs, note = _parse_specs(args.get("agents"), max_subagents)

        logger.info("Spawning %d sub-agents for goal: %s", len(specs), goal)
        results = run_team(
            specs,
            client=client,
            worker_env=worker_env,
            user_facts=user_facts,
            goal=goal,
            shared_context=shared_context,
            worker_steps=worker_steps,
            parallel=parallel,
        )
        report = format_team_report(goal, results)
        return f"{report}\n\n{note}" if note else report

    def preview(args: dict[str, Any]) -> str:
        goal = str(args.get("goal", "")).strip() or "(ไม่ระบุ)"
        raw = args.get("agents") or []
        lines = [f"สร้างทีม sub-agent เพื่อ: {goal}"]
        if isinstance(raw, list):
            for i, item in enumerate(raw[:max_subagents], 1):
                if isinstance(item, dict):
                    nm = str(item.get("name", f"agent-{i}")).strip() or f"agent-{i}"
                    role = str(item.get("role", "")).strip()
                    lines.append(f"  {i}. {nm}" + (f" — {role}" if role else ""))
            lines.append(f"รวม {min(len(raw), max_subagents)} ตัว (อ่านอย่างเดียว, รันพร้อมกัน)")
        return "\n".join(lines)

    return Tool(
        name="spawn_subagents",
        description=(
            "สร้างทีม 'sub-agent' หลายตัว (อ่านอย่างเดียว) ให้ช่วยกันทำงานย่อยแล้วรวมผลกลับมา. "
            "ใช้เมื่อผู้ใช้ขอให้แตกงานเป็นหลายมุม/หลายตัวช่วยกัน เช่น "
            "'สร้าง sub-agent 3 ตัวช่วยกันวิเคราะห์ NVDA'. "
            "แบ่งงานให้แต่ละตัวมีบทบาทต่างกันชัดเจน (เช่น งบการเงิน / เทคนิคอล / ข่าว). "
            "หลังได้ผลกลับมา ให้คุณรวบรวมและสรุปให้ผู้ใช้เอง"
        ),
        parameters=tool_spec(
            "spawn_subagents", "spawn a crew of read-only sub-agents",
            properties={
                "goal": {"type": "string", "description": "เป้าหมายรวมของทีม เช่น 'วิเคราะห์หุ้น NVDA'"},
                "context": {
                    "type": "string",
                    "description": "ข้อมูล/บริบทร่วมที่อยากให้ทุก sub-agent รับรู้ (ไม่บังคับ)",
                },
                "agents": {
                    "type": "array",
                    "description": f"รายการ sub-agent (สูงสุด {max_subagents} ตัว)",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "ชื่อเล่นของ sub-agent"},
                            "role": {"type": "string", "description": "บทบาท/มุมที่รับผิดชอบ"},
                            "task": {"type": "string", "description": "งานเฉพาะที่ต้องทำ (จำเป็น)"},
                        },
                        "required": ["task"],
                    },
                },
            },
            required=["goal", "agents"],
        ),
        handler=handler,
        dangerous=True,  # ปล่อยทีมทำงาน = action ที่ควรให้ผู้ใช้ยืนยันก่อน (FR-5)
        preview_fn=preview,
    )
