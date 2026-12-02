#!/usr/bin/env python3
"""Update DEEPSEEK_API_KEY without printing or logging the secret."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        raise SystemExit("Usage: set_deepseek_key.py <key>")
    key = sys.argv[1].strip()
    env_path = Path(os.getenv("HEAT_UP_ENV_FILE", Path(__file__).resolve().parents[1] / ".env"))
    lines = env_path.read_text().splitlines() if env_path.exists() else []
    lines = [line for line in lines if not line.startswith("DEEPSEEK_API_KEY=")]
    lines.append(f"DEEPSEEK_API_KEY={key}")
    env_path.write_text("\n".join(lines) + "\n")
    env_path.chmod(0o600)


if __name__ == "__main__":
    main()
