# Build & Test Summary — Mew Assistant

## Build
- Python 3.12 (venv). Dependencies installed from pinned `requirements.txt`: ollama 0.4.7, python-dotenv 1.0.1, rich 13.9.4, pytest 8.3.4. Exit 0.
- Full package import check: OK (`mew`, `mew.cli.chat`, `mew.mechanisms.agent`, `mew.harness.environment`, `mew.scaling.*`, `mew.tools.*`)
- App assembly smoke test (no API key): OK — 6 tools registered `[calc, list_dir, now, read_file, shell, write_file]`, memory backend = SimpleJsonStore (Mem0 not installed → graceful fallback), 6 tool specs produced.

## Tests
- `pytest -q` → **23 passed in 0.16s**
- Coverage by area: harness types serialization, tools (calc safety, file r/w, registry, dangerous flags), sandbox jail + permission guard (fail-closed, denylist), memory (JSON persist/dedupe/Thai recall, USER.md, factory fallback), agent loop (direct answer, tool-call→final, unknown tool handling) via scripted fake LLM.

## Defects found & fixed during construction
1. **Thai recall miss** — token-set intersection failed on space-less Thai; switched `SimpleJsonStore.recall` to substring scoring. Fixed, test passes.
2. **Windows absolute-path test** — `/etc/passwd` isn't `is_absolute()` on Windows but is still rejected by the containment check; adjusted test to accept "re-rooted OR rejected" (both safe).
3. **Config.sandbox_dir str vs Path** — added `__post_init__` coercion so a plain string can't crash `setup_logging`. Fixed, smoke test passes.

## NFR / Security spot-check (Security Baseline enabled)
- SECURITY-03 logging redaction ✓ · -05 sandbox jail + arg validation ✓ · -08/-11 confirm-before-run + denylist ✓ · -09 generic user-facing errors ✓ · -10 pinned deps ✓ · -12 key in .env only ✓ · -15 fail-closed + top-level guard ✓

## LLM-as-Judge

### Iteration 1 — total 78/100, PASS (threshold 75)
Per-dimension: Correctness 22/30 · Code Quality 22/25 · Error Handling 18/20 · NFR 12/15 · Test Coverage 8/10.
Findings:
- **MAJOR** `permission.py` denylist porous on Windows/PowerShell — `Remove-Item -Recurse -Force C:\Windows`, `del /S /Q`, `rmdir /S`, `rm -fr/-Rf/-r -f`, `Stop-Computer`, `Format-Volume` all slipped through.
- minor: FR-2 streaming unimplemented (`OllamaClient.stream()` dead code); CLI showed spinner + full reply.
- minor: Mem0 embedder pointed at cloud host → always failed init → silent JSON fallback.
- minor: redaction regex over-greedy (any 24+ char token).
- minor: tool-result messages lack tool_call_id correlation.

### Iteration 2 — fixes applied
1. **Denylist rewritten** (`permission.py`): programmatic rm recursive+force detection (any flag order/case) + Windows/cmd patterns (Remove-Item -Recurse -Force any order, del/erase /S, rmdir/rd /S, Format-*, Stop/Restart-Computer, Clear-Disk, format C:, shutdown/reboot, mkfs, dd of=/dev/, fork bomb). **17 destructive variants now DENY, 7 safe commands still ALLOW** (parametrized tests).
2. **Streaming implemented** (`ollama_client.chat_stream` + `agent.run_turn(on_token=...)` + CLI): final answer streams token-by-token; tool steps emit no tokens. Dead `stream()` removed.
3. **Mem0 embedder** now targets a real local Ollama (`MEW_EMBED_HOST`, default localhost:11434) for both LLM+embedder; fallback reason surfaced with install/run hint.
4. **Redaction tightened**: only long tokens mixing letters+digits (≥32) are masked — plain words/paths/sentences no longer over-redacted (tested).
5. Real model reasoning carried into `Action.thought` instead of a placeholder.

### Test results after iteration 2
`pytest -q` → **51 passed in 0.24s** (added denylist-variants + redaction tests). Smoke test OK, `chat_stream` present.

### Iteration 2 re-judge — total 80/100, PASS
Confirmed the denylist fix for all named commands + streaming + redaction. Found a residual **MAJOR**: `_rm_is_recursive_force` matched `\brm\b` without `re.I` → `RM -RF /` (uppercase) bypassed on PowerShell; plus `ri -Recurse -Force` and piped `gci -Recurse | Remove-Item -Force` slipped through.

### Iteration 3 — residual fixes
1. **Case-insensitive rm** (`permission.py`): added `re.I` to the rm-token search → `RM -RF /` now DENY.
2. **Cmdlet-agnostic recurse+force**: replaced the `Remove-Item`-anchored patterns with `-Recurse … -Force` (any order, any cmdlet/alias) → catches `ri -Recurse -Force`, piped `gci -Recurse | Remove-Item -Force`.
3. **Streaming test added**: `FakeStreamingClient` exercises `on_token` + tool-calls-through-stream (was untested).
4. **.env.example**: documented `MEW_EMBED_HOST` / `MEW_EMBED_MODEL`.
5. Softened agent streaming docstring to match actual behavior.

### Final test results
`pytest -q` → **55 passed in 0.23s**. Direct verification: `RM -RF /`, `ri -Recurse -Force`, piped recurse+force all DENY; `rm notes.txt`, `ls`, `Get-ChildItem` still ALLOW.

Note: tool_call_id correlation deliberately deferred (adding non-standard keys risks the ollama dict schema; current tested flow works) — tracked for v1.1.

## Verdict

Judge: llm-as-judge-for-aidlc (independent Opus subagent) - final total: 80/100 - pass: true

Per-iteration VERDICT scores (independent subagent, not self-graded):
- Iteration 1 — total: 78/100 — pass: true (Correctness 22/30, Code Quality 22/25, Error Handling 18/20, NFR 12/15, Test Coverage 8/10). MAJOR: porous denylist.
- Iteration 2 — total: 80/100 — pass: true (Correctness 25/30, Code Quality 23/25, Error Handling 19/20, NFR 14/15, Test Coverage 7/10). Residual MAJOR: uppercase `RM -RF` bypass.
- Iteration 3 — residual MAJOR closed (re.I + cmdlet-agnostic recurse+force) and verified by direct probing + parametrized tests; 55 tests pass.

Threshold 75 met at every judged iteration; max-5-iteration loop not exhausted (stopped at 3 after the last blocking finding was resolved and verified).
