from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

# Matches BalancerAPI ExperimentalSpecs.AllOrdered (lowercase API values).
SPEC_NAMES = [
    "pyromancer",
    "cryomancer",
    "aquamancer",
    "berserker",
    "defender",
    "revenant",
    "avenger",
    "crusader",
    "protector",
    "thunderlord",
    "spiritguard",
    "earthwarden",
    "assassin",
    "vindicator",
    "apothecary",
    "conjurer",
    "sentinel",
    "luminary",
]


def _team_value(team: dict[str, Any], key: str, default: float = 0.0) -> float:
    value = team.get(key, default)
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _spec_counts(team: dict[str, Any]) -> dict[str, int]:
    counts = {name: 0 for name in SPEC_NAMES}
    for spec in team.get("specs") or []:
        name = str(spec.get("spec", "")).lower()
        if name in counts:
            counts[name] += 1
    return counts


def _player_stats(team: dict[str, Any], field: str) -> tuple[float, float, float, float]:
    values: list[float] = []
    for spec in team.get("specs") or []:
        try:
            values.append(float(spec.get(field, 0)))
        except (TypeError, ValueError):
            values.append(0.0)
    if not values:
        return 0.0, 0.0, 0.0, 0.0
    arr = np.array(values, dtype=float)
    return float(arr.mean()), float(arr.std(ddof=0)), float(arr.max()), float(arr.min())


def row_features(doc: dict[str, Any]) -> dict[str, float | int | bool]:
    balance = doc["balance"]
    meta = doc.get("meta") or {}
    team0, team1 = balance[0], balance[1]

    w0 = _team_value(team0, "total_weight")
    w1 = _team_value(team1, "total_weight")
    wl0 = _team_value(team0, "total_win_loss")
    wl1 = _team_value(team1, "total_win_loss")
    kd0 = _team_value(team0, "total_net_kd_per_game")
    kd1 = _team_value(team1, "total_net_kd_per_game")
    talk0 = _team_value(team0, "total_talkers")
    talk1 = _team_value(team1, "total_talkers")

    n0 = len(team0.get("specs") or [])
    n1 = len(team1.get("specs") or [])

    feats: dict[str, float | int | bool] = {
        "team0_total_weight": w0,
        "team1_total_weight": w1,
        "delta_total_weight": w0 - w1,
        "abs_delta_total_weight": abs(w0 - w1),
        "team0_total_win_loss": wl0,
        "team1_total_win_loss": wl1,
        "delta_total_win_loss": wl0 - wl1,
        "team0_total_net_kd_per_game": kd0,
        "team1_total_net_kd_per_game": kd1,
        "delta_total_net_kd_per_game": kd0 - kd1,
        "team0_total_talkers": talk0,
        "team1_total_talkers": talk1,
        "team0_player_count": n0,
        "team1_player_count": n1,
        "total_off": int(doc.get("total_off", 0)),
        "season": int(meta.get("season", 0)),
        "iterations": int(meta.get("iterations", 0)),
        "duration_ms": float(meta.get("durationMs", meta.get("duration_ms", 0.0))),
    }

    for prefix, team in (("team0", team0), ("team1", team1)):
        for stat in ("weight", "win_loss", "net_kd_per_game"):
            mean, std, mx, mn = _player_stats(team, stat)
            feats[f"{prefix}_{stat}_mean"] = mean
            feats[f"{prefix}_{stat}_std"] = std
            feats[f"{prefix}_{stat}_max"] = mx
            feats[f"{prefix}_{stat}_min"] = mn

    c0 = _spec_counts(team0)
    c1 = _spec_counts(team1)
    for spec in SPEC_NAMES:
        feats[f"delta_spec_{spec}"] = c0[spec] - c1[spec]

    label = doc.get("label") or {}
    team0_won = label.get("team0_won")
    feats["team0_won"] = bool(team0_won) if team0_won is not None else False

    created = doc.get("created_at")
    feats["_created_at"] = str(created) if created is not None else ""
    feats["balance_id"] = str(doc.get("balance_id", ""))

    return feats


def build_feature_matrix(docs: list[dict[str, Any]]) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    rows = [row_features(doc) for doc in docs]
    return pd.DataFrame(rows)


def feature_columns(frame: pd.DataFrame) -> list[str]:
    exclude = {"team0_won", "_created_at", "balance_id"}
    return [c for c in frame.columns if c not in exclude]
