# AI-DLC State Tracking

## Project Information
- **Project Name**: Mew Assistant (มิว) — Jarvis-style personal AI assistant
- **Project Type**: Greenfield
- **Start Date**: 2026-06-13
- **Current Stage**: INCEPTION - Requirements Analysis

## Workspace State
- **Existing Code**: No (only a Python 3.12 `.venv` and a seed `requirements.txt`; no application source)
- **Programming Languages**: Python 3.12
- **Build System**: pip / requirements.txt
- **Reverse Engineering Needed**: No
- **Workspace Root**: c:\Project\Mew_Assistant

## Code Location Rules
- **Application Code**: Workspace root (NEVER in aidlc-docs/)
- **Documentation**: aidlc-docs/ only
- **Structure patterns**: See code-generation.md Critical Rules

## Extension Configuration
| Extension | Enabled | Decided At |
|---|---|---|
| Security Baseline | Yes | Requirements Analysis (user corrected Q8 → A) |
| Property-Based Testing | No | Requirements Analysis |

## Stage Progress
### 🔵 INCEPTION PHASE
- [x] Workspace Detection
- [x] Reverse Engineering (SKIPPED — greenfield)
- [x] Requirements Analysis
- [x] User Stories (SKIPPED — single-user personal tool)
- [x] Workflow Planning
- [x] Application Design (SKIPPED — component map captured in execution-plan.md)
- [x] Units Generation (inline — 4 units: foundation, harness-core, mechanisms, cli-app)

### 🟢 CONSTRUCTION PHASE
- [x] U1 foundation — Code Generation
- [x] U2 harness-core — Code Generation
- [x] U3 mechanisms — Code Generation
- [x] U4 cli-app — Code Generation
- [x] Build and Test (LLM-as-Judge: 78 → 80, PASS; 3 iterations) — awaiting Gate 4

### 🟡 OPERATIONS PHASE
- [x] Operations (local CLI ops summary; deploy decision = save artifacts only)

## Maintenance Cycle CR-1 — Local model crash fix (brownfield)
- **Opened**: 2026-06-13T13:20:00Z
- **Project Type (this cycle)**: Brownfield (existing v0.1 codebase)
- **Trigger**: Local model `scb10x/typhoon2.1-gemma3-4b` crashes llama-server at load; raw error leaks to user.
- **Root cause (verified)**: GGUF-embedded Jinja chat template uses constructs Ollama 0.30.6 can't parse (`selectattr ... 'tool_calls'`) → load-time crash on all request paths. Go-template override does not replace embedded Jinja. A normal tool-less model (`gemma:2b`) works once tools are omitted.

### Stage Progress (CR-1)
- [x] Workspace Detection (brownfield; v0.1 artifacts present)
- [x] Reverse Engineering (SKIPPED — system already documented in v0.1 artifacts + CLAUDE.md)
- [x] Requirements Analysis (5-Why) — gates fast-tracked at user direction ("ลองทำดู")
- [x] Construction — text-protocol fallback (DD-4) implemented + tested
- [ ] Operations (N/A — local CLI, no deploy)

### CR-1 Solution (implemented)
- **What**: text-protocol tool-calling fallback — `mew/llm/text_protocol.py` (pure: prompt render, JSON parse, transcript rewrite) + `OllamaClient._chat_text_protocol` with a sticky `_force_text_protocol` flag. Replaces the old "retry without tools" (which left Mew tool-less).
- **Tests**: `tests/test_text_protocol.py` (13 new) — full suite **68 passed**.
- **Live verification (real llama-server, Ollama local)**:
  - `gemma:2b` → fallback engages, model returns valid tool call `calc(expression="21*2")` ✅
  - `scb10x/typhoon2.1-gemma3-4b` → still 500s at load (embedded Jinja template broken regardless of tools); confirmed un-fixable at prompt layer and via Modelfile (Go-template override ≠ Jinja). Recommend a working-template model for tool use.

## Current Status
- **Lifecycle Phase**: MAINTENANCE (CR-1)
- **Current Stage**: CR-1 fix implemented & verified; agent loop untouched (contract preserved)
- **v0.1 Outcome**: Mew Assistant v0.1 built, tested (55 pass), judged (80/100 PASS), documented. Local run ready.
- **Post-CR-1**: tool-calling now degrades gracefully to text-protocol for tool-less-but-renderable models; full suite 68 pass.
