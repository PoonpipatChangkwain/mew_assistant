"""CLI REPL — wires the whole harness together and runs the chat loop (FR-2).

Commands: /exit, /reset, /memory, /help. Dangerous tools prompt for confirmation
via Rich before running (FR-5). All wiring lives here so the rest of the package
stays UI-agnostic.
"""

from __future__ import annotations

import threading

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.prompt import Confirm

from ..config import Config, load_config
from ..harness.environment import Environment
from ..llm import build_client
from ..logging_setup import setup_logging
from ..mechanisms.agent import Agent
from ..mechanisms.memory.factory import build_memory
from .model_picker import choose_models
from ..scaling.subagents import build_worker_registry, make_spawn_tool
from ..scaling.trace import TraceStore
from ..tools.builtins import build_default_registry
from ..tools.memory_tools import make_user_memory_tools
from ..tools.permission import PermissionGuard
from ..tools.sandbox import Sandbox

console = Console()

_BANNER = """[bold magenta]มิว (Mew)[/bold magenta] — ผู้ช่วยส่วนตัวของพี่ 🌸
พิมพ์คุยได้เลย · [dim]/help เพื่อดูคำสั่ง · /exit เพื่อออก[/dim]"""

_HELP = """[bold]คำสั่ง[/bold]
  [cyan]/help[/cyan]    แสดงคำสั่งทั้งหมด
  [cyan]/reset[/cyan]   ล้างบทสนทนาปัจจุบัน
  [cyan]/memory[/cyan]  ดูความจำที่มิวเก็บไว้
  [cyan]/memory clean[/cyan]  ล้างความจำขยะ/ซ้ำ/ขัดแย้ง (กวาดทั้งคลังครั้งเดียว)
  [cyan]/exit[/cyan]    ออกจากโปรแกรม"""


def _make_confirm_fn(console: Console):
    """Return a confirm function for the permission guard (FR-5)."""

    def confirm(preview: str) -> bool:
        console.print(Panel(preview, title="[yellow]ขออนุญาตก่อนนะพี่[/yellow]", border_style="yellow"))
        return Confirm.ask("[yellow]ให้มิวทำเลยไหม?[/yellow]", default=False)

    return confirm


def build_agent(config: Config | None = None) -> Agent:
    """Assemble the full agent stack from configuration."""
    config = config or load_config()
    setup_logging(config.log_level, config.sandbox_dir)

    sandbox = Sandbox(config.sandbox_dir)
    registry = build_default_registry(sandbox)
    guard = PermissionGuard(
        require_confirmation=config.require_confirmation,
        confirm_fn=_make_confirm_fn(console),
    )
    environment = Environment(registry, guard)
    memory = build_memory(config)
    # USER.md write tools need the UserFacts built above; register them now so
    # Mew can actually maintain its long-term facts file (FR-4 write side).
    for tool in make_user_memory_tools(memory.user_facts):
        registry.register(tool)
    trace_store = TraceStore(config.sandbox_dir / "traces")
    client = build_client(config)

    # Sub-agent teams (§4): give *only the top-level Mew* a spawn tool whose workers
    # run on a read-only Environment (no shell/write/memory-edit/spawn → no fork-bomb,
    # no concurrent confirm prompts, no write races). Built before registering the
    # spawn tool so workers can never see it themselves.
    if config.subagents_enabled:
        worker_env = Environment(build_worker_registry(registry), guard)
        registry.register(make_spawn_tool(
            client=client,
            worker_env=worker_env,
            user_facts=memory.user_facts,
            max_subagents=config.max_subagents,
            worker_steps=config.subagent_steps,
            parallel=config.subagents_parallel,
        ))

    return Agent(
        client=client,
        environment=environment,
        memory=memory,
        max_steps=config.max_agent_steps,
        max_repair=config.max_repair_attempts,
        trace_store=trace_store,
    )


def _handle_command(cmd: str, agent: Agent) -> bool:
    """Handle a /command. Returns False if the loop should exit."""
    cmd = cmd.strip().lower()
    if cmd in {"/exit", "/quit"}:
        console.print("[magenta]บ๊ายบาย เจอกันใหม่นะพี่ 👋[/magenta]")
        return False
    if cmd == "/help":
        console.print(_HELP)
    elif cmd == "/reset":
        agent.reset()
        console.print("[green]ล้างบทสนทนาแล้ว เริ่มใหม่ได้เลย[/green]")
    elif cmd in {"/memory clean", "/memory clear", "/memory cleanup"}:
        _clean_memory(agent)
    elif cmd == "/memory":
        items = agent.memory.store.all()
        backend = agent.memory.store.backend
        if items:
            body = "\n".join(f"• {m}" for m in items[-20:])
        else:
            body = "(ยังไม่มีความจำ)"
        console.print(Panel(body, title=f"ความจำ [{backend}]", border_style="cyan"))
    else:
        console.print(f"[red]ไม่รู้จักคำสั่ง {cmd} — /help เพื่อดูคำสั่ง[/red]")
    return True


def _clean_memory(agent: Agent) -> None:
    """Run a one-time whole-store consolidation (drop junk, merge duplicates)."""
    store = agent.memory.store
    with Progress(
        SpinnerColumn(),
        TextColumn("[cyan]กำลังกวาดความจำ (เทียบ/รวม/ลบขยะ)…[/cyan]"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    ) as progress:
        progress.add_task("clean", total=None)
        report = store.consolidate()

    if not report.supported:
        console.print(
            "[yellow]ความจำชุดนี้ยังไม่รองรับการล้างอัตโนมัติ "
            "(ต้องเปิด smart upsert + ใช้ Mem0)[/yellow]"
        )
        return
    if report.changed == 0:
        console.print("[green]ความจำสะอาดอยู่แล้ว ไม่มีอะไรต้องลบ ✨[/green]")
        return
    console.print(
        f"[green]ล้างความจำเรียบร้อย[/green] — ลบ {report.deleted} รายการ"
        f" · เขียนทับ {report.rewritten} รายการ ✨"
    )


def _warm_memory(store) -> None:
    """Load long-term memory (Mem0) before chat starts, with a visible timer.

    Mem0's first init is the slow part of startup; we run it on a thread and show
    an elapsed-time spinner so the user sees progress instead of a silent hang —
    and the chat loop doesn't begin until memory is ready.
    """
    if not hasattr(store, "ensure_ready"):
        return  # plain store (e.g. JSON) — nothing to warm up

    done = threading.Event()

    def _load() -> None:
        try:
            store.ensure_ready()
        finally:
            done.set()

    threading.Thread(target=_load, name="mem0-load", daemon=True).start()

    if done.wait(0.4):
        return  # loaded near-instantly — no need to flash a spinner

    with Progress(
        SpinnerColumn(),
        TextColumn("[cyan]กำลังโหลดความจำของมิว (mem0)…[/cyan]"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    ) as progress:
        progress.add_task("load", total=None)
        while not done.wait(0.1):
            pass
    console.print(f"[green]✓ ความจำพร้อมแล้ว[/green] [dim]({store.backend})[/dim]")


def run_repl(config: Config | None = None) -> None:
    """Start the interactive chat loop."""
    config = config or load_config()
    choose_models(config, console)  # pick brain + memory model for this session
    agent = build_agent(config)
    _warm_memory(agent.memory.store)

    console.print(Panel(_BANNER, border_style="magenta"))
    if not config.has_active_key:
        console.print(
            f"[yellow]⚠️  ยังไม่ได้ตั้ง {config.active_key_env} — "
            "มิวจะตอบไม่ได้จนกว่าจะตั้งใน .env[/yellow]"
        )

    while True:
        try:
            user_text = console.input("[bold cyan]พี่ ▸ [/bold cyan]").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[magenta]บ๊ายบายนะพี่ 👋[/magenta]")
            break

        if not user_text:
            continue
        if user_text.startswith("/"):
            if not _handle_command(user_text, agent):
                break
            continue

        streamed = {"started": False}

        def on_token(piece: str) -> None:
            if not streamed["started"]:
                console.print("[bold magenta]มิว ▸[/bold magenta] ", end="")
                streamed["started"] = True
            console.print(piece, end="", markup=False, highlight=False)

        result = agent.run_turn(user_text, on_token=on_token)

        if streamed["started"]:
            console.print()  # newline after the streamed reply
        else:
            # Non-streamed path (e.g. an error reply) — render as Markdown.
            console.print("[bold magenta]มิว ▸[/bold magenta] ", end="")
            console.print(Markdown(result.reply))
        if result.trace_path:
            console.print(f"[dim]· trace: {result.trace_path}[/dim]")
