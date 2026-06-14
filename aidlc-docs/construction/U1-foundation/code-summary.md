# Code Summary — U1 foundation

## Files
- `mew/__init__.py` — package metadata
- `mew/config.py` — `Config` dataclass + `load_config()` (.env → settings; coerces sandbox to Path)
- `mew/logging_setup.py` — structured logging with secret-redaction filter (SECURITY-03)
- `mew/persona.py` — มิว system prompt (เด็กผู้หญิง 18, ขี้เล่น, ไทย)
- `mew/llm/ollama_client.py` — Ollama Cloud client: `chat()` (+tool calls) and `stream()`; normalizes dict/object responses; timeouts + error handling (SECURITY-15)

## Implements
- FR-1 (Ollama Cloud connection, streaming, tool calling), NFR-1/2/3, persona

## NFR self-check
- API key only from env, never logged ✓ · external calls wrapped in try/except → `LLMError` ✓ · deps pinned ✓
