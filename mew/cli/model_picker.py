"""Session-start model picker — choose Mew's brain + memory extraction model.

Shown once when ``python main.py`` starts on an interactive terminal. The user
picks the main chat model and (optionally) an extraction model for long-term
memory. The brain can run on Ollama (Cloud or local), Google AI Studio (Gemini),
or Alibaba Cloud (Qwen); memory extraction stays on Ollama-compatible backends.
The choice mutates the in-memory :class:`Config`; nothing is persisted, so each
session can differ.

Skip it by setting ``MEW_SKIP_PICKER=1`` or running non-interactively (no TTY) —
then the ``.env`` defaults are used as-is.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

from rich.console import Console
from rich.prompt import Confirm, IntPrompt
from rich.table import Table

from ..config import Config
from ..logging_setup import get_logger

logger = get_logger()


@dataclass
class ModelChoice:
    """One selectable model and how to reach it."""

    label: str
    model: str
    host: str
    is_cloud: bool
    note: str = ""
    provider: str = "ollama"  # "ollama" | "gemini" | "alibaba"


def _cloud_presets(cloud_host: str) -> list[ModelChoice]:
    """Models served through Ollama Cloud (need OLLAMA_API_KEY)."""
    return [
        ModelChoice("deepseek-v3.1:671b", "deepseek-v3.1:671b", cloud_host, True,
                    "Cloud · เก่งสุด · ต้อง subscription"),
        ModelChoice("gemma4:31b", "gemma4:31b-cloud", cloud_host, True, "Cloud"),
    ]


def _external_presets(config: Config) -> list[ModelChoice]:
    """Brain models served by their own provider (OpenAI-compatible, not Ollama)."""
    return [
        ModelChoice(config.gemini_model, config.gemini_model, "", True,
                    "Google AI Studio · เร็ว · ต้อง GEMINI_API_KEY", provider="gemini"),
        ModelChoice(config.alibaba_model, config.alibaba_model, "", True,
                    "Alibaba Cloud · Qwen · ต้อง ALIBABA_API_KEY", provider="alibaba"),
    ]


def _mem_external_presets(config: Config) -> list[ModelChoice]:
    """Extraction models on external OpenAI-compatible providers (Gemini).

    Mem0 reaches these through its "openai" provider, so only Gemini's AI Studio
    endpoint (also OpenAI-compatible) qualifies — Alibaba's tool/JSON behaviour
    isn't wired for Mem0 yet, so it stays out of the memory list.
    """
    return [
        ModelChoice("gemini-2.5-flash", "gemini-2.5-flash", "", True,
                    "Google AI Studio · เร็ว/ถูก · ต้อง GEMINI_API_KEY", provider="gemini"),
    ]


def _mattr(model: object, key: str, default: object = None) -> object:
    """Read a field from an Ollama list entry (dict or pydantic object)."""
    if isinstance(model, dict):
        return model.get(key, default)
    return getattr(model, key, default)


# Embedder / reranker models can't act as a chat brain — hide them from the list.
_NON_CHAT_HINTS = ("embed", "bge", "rerank")


def _local_models(local_host: str) -> list[ModelChoice]:
    """Chat models actually pulled on the local Ollama.

    Cloud-registered models (e.g. gemini-3-flash-preview) also show up in
    ``ollama list`` but as tiny manifest stubs with an empty ``details.format``;
    real local models carry ``format == "gguf"``. We key off that to keep the
    local bucket clean, then drop embedder/reranker models that can't chat.
    """
    out: list[ModelChoice] = []
    try:
        import ollama

        for m in _mattr(ollama.Client(host=local_host).list(), "models", []) or []:
            name = _mattr(m, "model") or _mattr(m, "name")
            details = _mattr(m, "details", {}) or {}
            fmt = _mattr(details, "format", "") or ""
            if not name or not fmt:  # empty format → cloud stub, skip
                continue
            lower = str(name).lower()
            if any(h in lower for h in _NON_CHAT_HINTS):
                continue
            out.append(ModelChoice(str(name), str(name), local_host, False, "Local · ฟรี"))
    except Exception as exc:  # noqa: BLE001 - listing is best-effort
        logger.info("Could not list local Ollama models: %s", exc)
    return out


def _render_table(console: Console, choices: list[ModelChoice]) -> None:
    table = Table(show_header=True, header_style="bold magenta", border_style="dim")
    table.add_column("#", justify="right", style="cyan", no_wrap=True)
    table.add_column("โมเดล")
    table.add_column("หมายเหตุ", style="dim")
    for i, c in enumerate(choices, 1):
        table.add_row(str(i), c.label, c.note)
    console.print(table)


def _default_index(choices: list[ModelChoice], current_model: str) -> int:
    for i, c in enumerate(choices, 1):
        if c.model == current_model:
            return i
    return 1


def choose_models(config: Config, console: Console) -> None:
    """Interactively pick the brain + memory models; mutate ``config`` in place."""
    if os.environ.get("MEW_SKIP_PICKER", "").strip().lower() in {"1", "true", "yes", "on"}:
        return
    if not sys.stdin.isatty():
        return  # non-interactive (pipe/CI) — keep .env defaults

    local = _local_models(config.embed_host)
    # The brain can run on any provider; memory extraction (Mem0) is wired for
    # Ollama-compatible backends plus Gemini (both OpenAI-compatible to Mem0).
    main_choices = _cloud_presets(config.host) + _external_presets(config) + local
    mem_choices = _cloud_presets(config.host) + _mem_external_presets(config) + local
    if not main_choices:
        return

    try:
        _run_picker(config, console, main_choices, mem_choices)
    except (EOFError, KeyboardInterrupt):
        # No input available (piped/CI) or user bailed — keep the .env defaults.
        console.print("\n[dim]ข้ามการเลือกโมเดล ใช้ค่าตั้งต้นจาก .env[/dim]")


def _apply_main_choice(config: Config, choice: ModelChoice) -> None:
    """Point the config at the chosen brain, per provider."""
    config.provider = choice.provider
    if choice.provider == "gemini":
        config.gemini_model = choice.model
    elif choice.provider == "alibaba":
        config.alibaba_model = choice.model
    else:  # ollama (cloud or local)
        config.model = choice.model
        config.host = choice.host


def _apply_mem_choice(config: Config, choice: ModelChoice) -> None:
    """Point the config's Mem0 extraction LLM at the chosen model, per provider."""
    config.mem0_llm_provider = choice.provider
    config.mem0_llm_model = choice.model
    config.mem0_llm_host = choice.host
    config.mem0_llm_is_cloud = choice.is_cloud
    if choice.provider == "gemini":
        # Mem0's "openai" provider reaches Gemini via AI Studio's compatible API.
        config.mem0_llm_base_url = config.gemini_base_url
        config.mem0_llm_api_key = config.gemini_api_key
    else:  # ollama: cloud deepseek uses the Ollama key; local models ignore the key
        config.mem0_llm_base_url = "https://ollama.com/v1"
        config.mem0_llm_api_key = config.api_key


def _run_picker(
    config: Config,
    console: Console,
    main_choices: list[ModelChoice],
    mem_choices: list[ModelChoice],
) -> None:
    console.print("[bold magenta]เลือกสมองหลักของมิว 🧠[/bold magenta]")
    _render_table(console, main_choices)
    main_idx = IntPrompt.ask(
        "[cyan]เลือกหมายเลข[/cyan]",
        choices=[str(i) for i in range(1, len(main_choices) + 1)],
        default=_default_index(main_choices, config.model),
        show_choices=False,
    )
    main = main_choices[main_idx - 1]
    _apply_main_choice(config, main)
    console.print(f"[green]✓ สมองหลัก:[/green] {main.label} [dim]({main.note})[/dim]")
    if main.is_cloud and not config.has_active_key:
        console.print(f"[yellow]⚠️  ต้องตั้ง {config.active_key_env} ใน .env นะพี่[/yellow]")

    # --- memory extraction model -------------------------------------------------
    console.print()
    use_llm = Confirm.ask(
        "[cyan]ให้มิวใช้ LLM ช่วยกลั่น/เทียบ-เขียนทับความจำไหม?[/cyan] "
        "[dim](ใช้ = กรองขยะ + เขียนทับ fact ที่เปลี่ยนไป | ไม่ใช้ = เก็บตรงๆ ค้นด้วย bge-m3 ฟรี)[/dim]",
        default=config.mem0_smart_upsert,
    )
    # Drives our semantic-upsert judge (dedupe/overwrite/junk-filter). We do our
    # own extraction in that path, so Mem0's native infer stays off either way.
    config.mem0_smart_upsert = use_llm
    config.mem0_infer = False
    if not use_llm:
        console.print("[green]✓ ความจำ:[/green] ไม่ใช้ LLM (embeddings ล้วน)")
        return

    console.print("[bold magenta]เลือกโมเดลสกัดความจำ[/bold magenta] "
                  "[dim](Ollama หรือ Gemini)[/dim]")
    _render_table(console, mem_choices)
    mem_idx = IntPrompt.ask(
        "[cyan]เลือกหมายเลข[/cyan]",
        choices=[str(i) for i in range(1, len(mem_choices) + 1)],
        default=_default_index(mem_choices, config.mem0_llm_model),
        show_choices=False,
    )
    mem = mem_choices[mem_idx - 1]
    _apply_mem_choice(config, mem)
    console.print(f"[green]✓ ความจำ:[/green] สกัดด้วย {mem.label} [dim]({mem.note})[/dim]")
    if mem.provider == "gemini" and not (config.gemini_api_key or "").strip():
        console.print("[yellow]⚠️  ต้องตั้ง GEMINI_API_KEY ใน .env ไม่งั้นมิวจะ fallback "
                      "เป็นเก็บความจำแบบ embeddings ล้วน[/yellow]")
