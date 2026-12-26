"""Lightweight zero-dependency .env loader for CLI, providers, and Streamlit UI."""

from __future__ import annotations

import os
from pathlib import Path


def load_dotenv(env_path: Path | None = None) -> Path | None:
    """Load key=value pairs from `.env` into `os.environ` without overwriting existing vars."""
    candidates: list[Path] = []
    if env_path is not None:
        candidates.append(env_path)
    else:
        candidates.append(Path.cwd() / ".env")
        # src/reg_radar/config.py -> repo root is 2 levels up
        candidates.append(Path(__file__).resolve().parents[2] / ".env")

    for path in candidates:
        if not path.is_file():
            continue
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
                val = val[1:-1]
            if key and val and not os.environ.get(key):
                os.environ[key] = val
        return path
    return None
