"""Entry point for Mew (มิว) — starts the CLI chat.

Usage:
    python main.py
"""

from __future__ import annotations

import sys

from mew.cli.chat import run_repl
from mew.config import load_config


def main() -> int:
    try:
        run_repl(load_config())
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:  # noqa: BLE001 - top-level guard (SECURITY-15)
        print(f"เกิดข้อผิดพลาดที่จัดการไม่ได้: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
