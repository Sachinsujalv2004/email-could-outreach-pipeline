"""Small JSON storage helpers for pipeline artifacts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"


def save_json(filename: str, data: Any) -> Path:
    """Save a Python object to a JSON file inside the data directory."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / filename
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
    return path


def load_json(filename: str) -> Any:
    """Load a JSON file from the data directory. Missing files return an empty list."""
    path = DATA_DIR / filename
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)
