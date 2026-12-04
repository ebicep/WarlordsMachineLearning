from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BalanceExportRecord:
    """One line in data/balances.jsonl."""

    balance_id: str
    game_id: str | None
    created_at: str
    total_off: int
    balance: list[dict[str, Any]]
    meta: dict[str, Any]
    input: dict[str, Any]
    label: dict[str, bool]
    export_valid: bool
    export_errors: list[str]

    def to_json(self) -> dict[str, Any]:
        return {
            "balance_id": self.balance_id,
            "game_id": self.game_id,
            "created_at": self.created_at,
            "total_off": self.total_off,
            "balance": self.balance,
            "meta": self.meta,
            "input": self.input,
            "label": self.label,
            "export_valid": self.export_valid,
            "export_errors": self.export_errors,
        }


def compute_total_off(balance: list[dict[str, Any]]) -> int:
    """Matches API total_off: count of players with off=true across both teams."""
    total = 0
    for team in balance:
        for spec in team.get("specs") or []:
            if spec.get("off"):
                total += 1
    return total
