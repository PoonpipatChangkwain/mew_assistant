# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

มิว (Mew) is a Jarvis-style personal AI assistant: an **agent** that plans → acts → observes → repairs, not just a chatbot. Persona is an 18-year-old girl, playful, Thai-first (English when the user uses English). The codebase, docs, and user-facing strings are predominantly Thai — match that when editing.

Built through the **AI-DLC** process; the requirements, plans, and audit trail live in [`aidlc-docs/`](aidlc-docs/). When changing behavior, check the relevant `aidlc-docs/` doc — requirement IDs (FR-*, SECURITY-*, DD-*, NFR-*, Q*) are referenced throughout the code in comments and tie back to those docs.

## Commands

```powershell
.\.venv\Scripts\Activate.ps1     # activate the Python 3.12 venv
pip install -r requirements.txt
python main.py                   # run the REPL (entry point)
pytest -q                        # run all tests
pytest tests/test_agent_loop.py::test_direct_answer_no_tools   # run a single test
```

There is no lint/format/typecheck tooling configured — don't invent one.

In-chat commands: `/help`, `/reset`, `/memory`, `/exit`.

## Architecture: the 3-layer harness

The core idea (from the harness design in `aidlc-docs/`) is that the model emits free-form text + tool calls, and the harness turns those into **typed, inspectable, serializable objects** so the rest of the system reasons over data, not strings. Layers, in dependency order:

- **§2 Interface — [`mew/harness/`](mew/harness/)**: [`types.py`](mew/harness/types.py) defines the frozen dataclasses (`Thought`, `ToolCall`, `Action`, `Observation`, `StepResult`). [`environment.py`](mew/harness/environment.py) is the **single chokepoint for all tool execution** — `Environment.execute()` does denylist → confirm → run → return `Observation`, and **never raises for tool errors**. Nothing else calls tool handlers directly; that's what makes the boundary safe.
- **§3 Mechanisms — [`mew/mechanisms/`](mew/mechanisms/)**: [`agent.py`](mew/mechanisms/agent.py) is the plan/act/observe loop (`Agent.run_turn`). [`repair.py`](mew/mechanisms/repair.py) is bounded retry (`RepairPolicy`: retry a failing tool up to N times, then tell the model to stop and ask the user). [`memory/`](mew/mechanisms/memory/) is the long-term store.
- **§4 Scaling — [`mew/scaling/`](mew/scaling/)**: [`trace.py`](mew/scaling/trace.py) writes each turn as an inspectable JSON trace under `<sandbox>/traces/`; [`workflow.py`](mew/scaling/workflow.py) is scaffold for multi-agent runs. **Single-agent in v1** — these exist to make a run a shareable artifact for future multi-agent work, not because multi-agent is implemented.

Supporting modules: [`mew/llm/`](mew/llm/) (chat backends), [`mew/tools/`](mew/tools/) (the tools + their safety wrappers), [`mew/cli/`](mew/cli/) (REPL + wiring).

### The agent loop (`Agent.run_turn`)

Per user turn: build system message (persona + memory context) → call model with tool specs → if it wants tools, execute each through `Environment` and feed `Observation` back as a `role: "tool"` message → repeat until the model answers without tools or `max_steps` is hit (then `_force_final` asks for a no-tools summary). Streaming and native tool-calling coexist: tool-deciding turns carry empty content, so in practice only the final answer streams token-by-token via `on_token`.

### Where it's all wired together

[`mew/cli/chat.py`](mew/cli/chat.py) `build_agent()` is the composition root — it assembles `Sandbox` → registry → `PermissionGuard` → `Environment` → memory → `Agent`. **All UI/wiring lives in `cli/` so the rest of the package stays UI-agnostic.** If you add a tool or change construction, this is the place.

## LLM backends

Three providers behind one `chat()`/`chat_stream()` interface, chosen by `config.provider`:
- `ollama` (default) — Ollama Cloud / local, [`ollama_client.py`](mew/llm/ollama_client.py)
- `gemini`, `alibaba` — OpenAI-compatible, [`openai_client.py`](mew/llm/openai_client.py)

[`factory.py`](mew/llm/factory.py) `build_client()` routes on the provider so the harness stays provider-blind. The session **model picker** ([`cli/model_picker.py`](mew/cli/model_picker.py)) runs at startup to set provider + model. The Ollama client retries once **without tools** if a model's chat template can't do tool-calling (see `_looks_like_tool_unsupported`) — small local models hit this.

## Memory (DD-1)

[`memory/factory.py`](mew/mechanisms/memory/factory.py) builds a `MemoryBundle` = long-term `store` + `USER.md` (`UserFacts`):
- **Mem0** ([`mem0_store.py`](mew/mechanisms/memory/mem0_store.py)) runs fully in-process (bge-m3 embedder on **local** Ollama + embedded Qdrant under the sandbox). Its init is heavy, so `LazyMemoryStore` warms it on a background thread (the CLI shows a spinner) and queues writes through a daemon worker — **chat turns never block on memory**.
- **JSON fallback** ([`base.py`](mew/mechanisms/memory/base.py) `SimpleJsonStore`) is used transparently if Mem0 can't initialize → Mew always has memory.
- **`USER.md`** (`mew_sandbox/USER.md`) is the stable user-facts file, read every turn into the system prompt. Mew updates it only via the `edit_user_md`/`append_user_md` tools ([`memory_tools.py`](mew/tools/memory_tools.py)).

## Security model (the part to be careful with)

This is a tool-using agent that can run shell commands and write files. Three layers, all in [`mew/tools/`](mew/tools/), and **all reached only through `Environment.execute`**:

1. **Sandbox jail** ([`sandbox.py`](mew/tools/sandbox.py)): every file/shell path resolves through `Sandbox.resolve()`, which **fails closed** on `..` traversal or absolute escapes. Everything lives under `mew_sandbox/` (`MEW_SANDBOX_DIR`).
2. **Denylist** ([`permission.py`](mew/tools/permission.py) `check_command`): hard-blocks destructive shell commands. The patterns cover **both POSIX and Windows PowerShell/cmd** (`rm -rf`, fork bombs, `Remove-Item -Recurse -Force`, `Format-Volume`, `del /S`, etc.) because the shell tool runs **PowerShell on Windows** (the primary target). Add patterns here, not elsewhere.
3. **Confirm-before-run** ([`permission.py`](mew/tools/permission.py) `confirm`): tools marked `dangerous=True` (mutate state — `shell`, `write_file`) require user confirmation; **no confirm function available → deny** (fail closed).

Other invariants to preserve:
- **Secrets never logged**: [`logging_setup.py`](mew/logging_setup.py) installs a redacting filter on every handler. API keys come from `.env`/env only (never hardcoded). Don't log raw commands/args that may contain keys.
- **Errors to the user are generic**; details go to the log (`Observation.error` carries a code, `output` is user-safe Thai).
- When adding a tool, set `dangerous=True` if it mutates state, give it a `preview_fn` for the confirmation prompt, and register it in [`builtins.py`](mew/tools/builtins.py) (or in `build_agent` for memory tools).

## Testing conventions

Tests inject a **`FakeClient`** that returns scripted `ChatResult`s (see [`tests/test_agent_loop.py`](tests/test_agent_loop.py)) — no network. Build memory with `prefer_mem0=False` and a `PermissionGuard(require_confirmation=False)` to auto-allow tools in tests. Tests run against a temp `Sandbox(tmp_path)`, never the real `mew_sandbox/`.

## Configuration

All config flows through [`config.py`](mew/config.py) `load_config()` (reads `.env` via dotenv) into a `Config` dataclass. Notable knobs: `MEW_MAX_STEPS` (loop bound), `MEW_MAX_REPAIR` (bounded-repair attempts), `MEW_REQUIRE_CONFIRMATION`, `MEW_MEM0_INFER` (LLM fact-extraction off by default — embeddings-only, no cost). See [`.env.example`](.env.example) for the full annotated list.
