# Code Summary — U3 mechanisms (§3 + §4 scaffold)

## Files
- `mew/mechanisms/agent.py` — `Agent`: plan→act→observe→repair loop; native tool-calling; feeds observations back; step budget; records to TraceStore
- `mew/mechanisms/repair.py` — `RepairPolicy`: bounded retries per tool, then ask user (Q7)
- `mew/mechanisms/memory/base.py` — `MemoryStore` ABC + `SimpleJsonStore` (Thai-aware substring recall, dependency-free)
- `mew/mechanisms/memory/user_facts.py` — `UserFacts` (USER.md create/read/append/overwrite)
- `mew/mechanisms/memory/mem0_store.py` — `Mem0Store` adapter (lazy import, Ollama-configured, version-defensive)
- `mew/mechanisms/memory/factory.py` — `build_memory()`: Mem0 first, JSON fallback; `MemoryBundle.build_context()`
- `mew/scaling/trace.py` — `TraceStore`/`TraceRecord` (append-only JSON traces)
- `mew/scaling/workflow.py` — `Workflow`/`WorkflowStep`/`ExecutionState` (serializable, multi-agent-ready)

## Implements
- §3 Mechanisms (FR-4: planning, memory, tool use, bounded repair), §4 scaffold (FR-7)

## NFR self-check
- Memory failures never crash a turn (best-effort, logged) ✓ · Mem0 unavailable → graceful fallback (DD-1) ✓ · traces serialize without a wall-clock (deterministic ids) ✓
