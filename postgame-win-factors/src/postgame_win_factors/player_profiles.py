"""Per-player career per-game averages from historical counted CTF exports."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from postgame_win_factors.dataset import game_from_export
from postgame_win_factors.features import PLAYER_SUM_FIELDS, is_no_mercy_blowout
from postgame_win_factors.balance_input import normalize_player_id
from postgame_win_factors.normalize import coerce_int, parse_exact_date, player_uuid_str


@dataclass
class PlayerProfileStore:
    """Running mean of in-game stats per player UUID."""

    _sums: dict[str, dict[str, float]] = field(default_factory=dict)
    _counts: dict[str, int] = field(default_factory=dict)
    _field_totals: dict[str, float] = field(default_factory=dict)
    _field_games: int = 0

    def games_played(self, player_id: str) -> int:
        player_id = normalize_player_id(player_id)
        return self._counts.get(player_id, 0)

    def mean(self, player_id: str, stat: str) -> float | None:
        player_id = normalize_player_id(player_id)
        if player_id not in self._sums or stat not in self._sums[player_id]:
            return None
        count = self._counts[player_id]
        if count <= 0:
            return None
        return self._sums[player_id][stat] / count

    def global_mean(self, stat: str) -> float:
        if self._field_games <= 0 or stat not in self._field_totals:
            return 0.0
        return self._field_totals[stat] / self._field_games

    def average_player_row(self) -> dict[str, float]:
        return {stat: self.global_mean(stat) for stat in PLAYER_SUM_FIELDS}

    def player_game_row(self, player_id: str) -> dict[str, float]:
        player_id = normalize_player_id(player_id)
        row: dict[str, float] = {}
        for stat in PLAYER_SUM_FIELDS:
            val = self.mean(player_id, stat)
            row[stat] = val if val is not None else self.global_mean(stat)
        return row

    def player_row_with_source(self, player_id: str) -> tuple[dict[str, float], str]:
        """Return stat row and ``dataset_average`` when the player has no games in the export."""
        player_id = normalize_player_id(player_id)
        if self.games_played(player_id) <= 0:
            return self.average_player_row(), "dataset_average"
        return self.player_game_row(player_id), "player_mean"

    def observe_game(self, game: dict[str, Any]) -> None:
        players = game.get("players") or {}
        if not isinstance(players, dict):
            return
        seen_uuids: set[str] = set()
        for roster in players.values():
            if not isinstance(roster, list):
                continue
            for player in roster:
                if not isinstance(player, dict):
                    continue
                pid = player_uuid_str(player)
                if not pid or pid in seen_uuids:
                    continue
                seen_uuids.add(pid)
                acc = self._sums.setdefault(pid, {})
                for stat in PLAYER_SUM_FIELDS:
                    v = float(coerce_int(player.get(stat)))
                    acc[stat] = acc.get(stat, 0.0) + v
                    self._field_totals[stat] = self._field_totals.get(stat, 0.0) + v
                self._counts[pid] = self._counts.get(pid, 0) + 1
                self._field_games += 1

    def to_dump(self) -> dict[str, Any]:
        return {
            "sums": self._sums,
            "counts": dict(self._counts),
            "field_totals": dict(self._field_totals),
            "field_games": int(self._field_games),
        }

    @classmethod
    def from_dump(cls, data: dict[str, Any]) -> PlayerProfileStore:
        counts = {str(k): int(v) for k, v in (data.get("counts") or {}).items()}
        return cls(
            _sums=data.get("sums") or {},
            _counts=counts,
            _field_totals=data.get("field_totals") or {},
            _field_games=int(data.get("field_games") or 0),
        )


def build_player_profiles(
    export_docs: list[dict[str, Any]],
    *,
    no_mercy: bool = True,
    before: datetime | None = None,
) -> PlayerProfileStore:
    """Chronological profile build; optional ``before`` excludes that game and later (leakage-safe)."""
    dated: list[tuple[datetime, dict[str, Any]]] = []
    for doc in export_docs:
        game = game_from_export(doc)
        if game is None:
            continue
        if no_mercy and is_no_mercy_blowout(game):
            continue
        dt = parse_exact_date(game)
        if dt is None:
            continue
        dated.append((dt, game))

    dated.sort(key=lambda item: item[0])
    store = PlayerProfileStore()
    for dt, game in dated:
        if before is not None and dt >= before:
            break
        store.observe_game(game)
    return store


def roster_to_profile_rows(
    roster: list[str],
    profiles: PlayerProfileStore,
) -> list[dict[str, float]]:
    return [profiles.player_game_row(pid) for pid in roster]


def roster_player_details(
    roster: list[str],
    profiles: PlayerProfileStore,
) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for pid in roster:
        pid_n = normalize_player_id(pid)
        games = profiles.games_played(pid_n)
        _, source = profiles.player_row_with_source(pid_n)
        details.append(
            {
                "uuid": pid_n,
                "games_in_dataset": games,
                "profile_source": source,
            }
        )
    return details
