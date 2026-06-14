"""Structured logging with secret redaction (SECURITY-03).

Logs go to stderr and to ``<sandbox>/mew.log``. A filter scrubs anything that
looks like an API key / bearer token so secrets never reach the log sink.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

_SECRET_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"(OLLAMA_API_KEY\s*[=:]\s*)\S+", re.IGNORECASE),
    # Key-shaped tokens only: long AND mixing letters+digits (avoids redacting
    # plain words, file paths, or hashes-without-digits — protects NFR-3).
    re.compile(r"\b(?=[A-Za-z0-9_\-]*[A-Za-z])(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{32,}\b"),
]


class _RedactingFilter(logging.Filter):
    """Replace secret-looking substrings in every log record's message."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        redacted = msg
        for pat in _SECRET_PATTERNS:
            redacted = pat.sub(_mask, redacted)
        if redacted != msg:
            record.msg = redacted
            record.args = ()
        return True


def _mask(match: "re.Match[str]") -> str:
    groups = match.groups()
    prefix = groups[0] if groups else ""
    return f"{prefix}***REDACTED***"


def setup_logging(level: str = "INFO", sandbox_dir: Path | None = None) -> logging.Logger:
    """Configure the ``mew`` logger once and return it. Idempotent."""
    logger = logging.getLogger("mew")
    if logger.handlers:  # already configured
        return logger

    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    redactor = _RedactingFilter()

    stream = logging.StreamHandler()
    stream.setFormatter(fmt)
    stream.addFilter(redactor)
    logger.addHandler(stream)

    if sandbox_dir is not None:
        try:
            sandbox_dir.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(sandbox_dir / "mew.log", encoding="utf-8")
            file_handler.setFormatter(fmt)
            file_handler.addFilter(redactor)
            logger.addHandler(file_handler)
        except OSError:
            # Logging must never crash the app — fail open to stderr-only.
            logger.warning("Could not open log file in sandbox; logging to stderr only")

    logger.propagate = False
    return logger


def get_logger() -> logging.Logger:
    return logging.getLogger("mew")
