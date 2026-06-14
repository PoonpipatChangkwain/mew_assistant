# Code Summary — U2 harness-core (§2 Interface + tools)

## Files
- `mew/harness/types.py` — typed `Thought`, `ToolCall`, `Action`, `Observation`, `StepResult`, `StepStatus` (all `to_dict()`-serializable → inspectable)
- `mew/harness/environment.py` — `Environment`: single uniform surface; denylist → confirm → execute → typed `Observation`; never raises into the loop
- `mew/tools/registry.py` — `Tool` + `ToolRegistry` + JSON-schema `tool_spec()`
- `mew/tools/sandbox.py` — `Sandbox` path-jail (rejects traversal/escape; SECURITY-05)
- `mew/tools/permission.py` — `PermissionGuard`: denylist for destructive commands + confirm-before-run, fail-closed
- `mew/tools/util_tools.py` — `now`, `calc` (AST-safe evaluator, no code exec)
- `mew/tools/file_tools.py` — `read_file`/`write_file`/`list_dir` (sandboxed, size-capped)
- `mew/tools/shell_tool.py` — `shell` (PowerShell on Windows, cwd=sandbox, timeout, output-capped)
- `mew/tools/builtins.py` — assembles the default registry

## Implements
- §2 Interface (FR-3), tools (FR-4), permission (FR-5), sandbox (FR-6)

## NFR self-check
- All file/shell paths jailed to sandbox ✓ · dangerous tools require confirm ✓ · calc cannot execute code ✓ · generic error to user on internal failure (SECURITY-09) ✓
