from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd


def default_data_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "balances.jsonl"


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


def load_balances_dataframe(path: Path | None = None, *, valid_only: bool = True) -> pd.DataFrame:
    rows = load_jsonl(path, valid_only=valid_only)
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows)
