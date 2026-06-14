# Code Summary — U4 cli-app

## Files
- `mew/cli/chat.py` — `build_agent()` wires the full stack; `run_repl()` REPL with Rich; `/help /reset /memory /exit`; confirm-before-run prompt via Rich
- `main.py` — entry point with top-level error guard (SECURITY-15)
- `.env.example` — config template (OLLAMA_API_KEY, MEW_MODEL=deepseek-v3.1:671b, …)
- `.gitignore` — ignores `.env`, `mew_sandbox/`, caches
- `README.md` — architecture, install, run, security notes
- `tests/` — 5 test modules (harness types, tools, sandbox/permission, memory, agent loop)

## Implements
- FR-2 (CLI chat), FR-5 confirmation UI, project wiring

## NFR self-check
- API key warning shown when missing (graceful) ✓ · UI layer isolated from core (rest of package UI-agnostic) ✓ · all tests pass ✓
