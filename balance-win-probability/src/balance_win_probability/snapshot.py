from __future__ import annotations

from typing import Any

from balance_win_probability.features import row_features


def _requested_count(team: dict[str, Any]) -> int:
    total = 0
    for spec in team.get("specs") or []:
        if spec.get("requested"):
            total += 1
    return total


def star_form_row(doc: dict[str, Any]) -> dict[str, float]:
    full = row_features(doc)
    return {
        "delta_weight_max": float(full["team0_weight_max"] - full["team1_weight_max"]),
        "abs_delta_weight_max": float(abs(full["team0_weight_max"] - full["team1_weight_max"])),
        "delta_win_loss_max": float(full["team0_win_loss_max"] - full["team1_win_loss_max"]),
        "delta_net_kd_max": float(full["team0_net_kd_per_game_max"] - full["team1_net_kd_per_game_max"]),
        "delta_win_loss_mean": float(full["team0_win_loss_mean"] - full["team1_win_loss_mean"]),
        "delta_net_kd_mean": float(full["team0_net_kd_per_game_mean"] - full["team1_net_kd_per_game_mean"]),
    }


def requested_row(doc: dict[str, Any]) -> dict[str, float]:
    balance = doc["balance"]
    team0, team1 = balance[0], balance[1]
    r0 = _requested_count(team0)
    r1 = _requested_count(team1)
    return {
        "team0_requested_count": float(r0),
        "team1_requested_count": float(r1),
        "delta_requested_count": float(r0 - r1),
        "abs_delta_requested_count": float(abs(r0 - r1)),
    }
