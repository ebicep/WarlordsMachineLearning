from __future__ import annotations

from typing import Any

from postgame_win_factors.normalize import _parse_number


def flatten_player_abilities(player: dict[str, Any]) -> dict[str, float]:
    stats = player.get("ability_stats") or {}
    if not isinstance(stats, dict):
        return {}

    out: dict[str, float] = {}
    for ability_name, ability_data in stats.items():
        if not isinstance(ability_data, dict):
            continue
        prefix = f"ability_{ability_name}"
        for key, value in ability_data.items():
            if key == "_class":
                continue
            if isinstance(value, (int, float)):
                out[f"{prefix}_{key}"] = float(value)
            elif isinstance(value, dict):
                for sub_key, sub_val in value.items():
                    if isinstance(sub_val, (int, float)):
                        out[f"{prefix}_{key}_{sub_key}"] = float(sub_val)
            elif isinstance(value, str):
                try:
                    out[f"{prefix}_{key}"] = float(value)
                except ValueError:
                    pass
    return out


def aggregate_team_abilities(players: list[dict[str, Any]]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for player in players:
        for key, value in flatten_player_abilities(player).items():
            totals[key] = totals.get(key, 0.0) + value
    return totals


def aggregate_per_life_sums(player: dict[str, Any], field: str) -> int:
    data = player.get(field) or []
    if not isinstance(data, list):
        return 0
    total = 0
    for item in data:
        if isinstance(item, list):
            total += sum(_parse_number(x) for x in item)
        else:
            total += int(_parse_number(item))
    return int(total)
