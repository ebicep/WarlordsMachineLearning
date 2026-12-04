from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def default_data_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "data"


def default_data_path() -> Path:
    return default_data_dir() / "games.jsonl"


def default_balance_path() -> Path:
    return default_data_dir() / "balance.json"


def game_from_export(doc: dict[str, Any]) -> dict[str, Any] | None:
    game = doc.get("game")
    if isinstance(game, dict):
        return game
    if "winner" in doc and "players" in doc:
        return doc
    return None


def load_jsonl(path: Path | None = None, *, valid_only: bool = True) -> list[dict[str, Any]]:
    path = path or default_data_path()
    if not path.is_file():
        raise FileNotFoundError(f"Missing export file: {path}")

    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8-sig") as handle:
        for line_no, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                doc = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {line_no} of {path}") from exc
            if valid_only and not doc.get("export_valid"):
                continue
            rows.append(doc)
    return rows
