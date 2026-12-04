from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class GameExportRecord:
    export_valid: bool
    export_errors: list[str]
    game_id: str | None
    exact_date: str | None
    game: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "export_valid": self.export_valid,
            "export_errors": self.export_errors,
            "game_id": self.game_id,
            "exact_date": self.exact_date,
            "game": self.game,
        }
