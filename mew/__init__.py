"""Mew (มิว) — a Jarvis-style personal AI assistant on Ollama Cloud.

Package layout:
    config / logging_setup / persona   — foundation
    llm/                               — Ollama Cloud client
    harness/                           — §2 Interface (typed actions/observations)
    tools/                             — tool registry + sandboxed tools
    mechanisms/                        — §3 agent loop, repair, memory
    scaling/                           — §4 trace / workflow scaffolding
    cli/                               — REPL chat
"""

__version__ = "0.1.0"
