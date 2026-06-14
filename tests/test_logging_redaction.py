"""Tests for secret redaction in logs (SECURITY-03) without over-redacting."""

import logging

from mew.logging_setup import _RedactingFilter


def _redact(message: str) -> str:
    record = logging.LogRecord("mew", logging.INFO, __file__, 1, message, None, None)
    _RedactingFilter().filter(record)
    return record.getMessage()


def test_redacts_bearer_token():
    out = _redact("Authorization: Bearer sk-abcd1234efgh5678ijkl9012mnop")
    assert "***REDACTED***" in out
    assert "sk-abcd1234" not in out


def test_redacts_api_key_assignment():
    out = _redact("OLLAMA_API_KEY=secretvalue1234567890abcdef")
    assert "***REDACTED***" in out
    assert "secretvalue1234567890" not in out


def test_redacts_long_keyish_token():
    out = _redact("using key a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7")
    assert "***REDACTED***" in out


def test_does_not_redact_plain_words_or_paths():
    msg = "Loaded module mew.mechanisms.memory.factory from C:/Project/Mew_Assistant"
    out = _redact(msg)
    # No mixed letter+digit 32+ char token here → nothing redacted.
    assert out == msg


def test_does_not_redact_normal_sentence():
    msg = "Long-term memory: Mem0 backend unavailable, using JSON fallback"
    assert _redact(msg) == msg
