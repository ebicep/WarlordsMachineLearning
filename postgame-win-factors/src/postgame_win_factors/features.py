from __future__ import annotations

from typing import Any

import pandas as pd

from postgame_win_factors.ability_features import aggregate_per_life_sums, aggregate_team_abilities
from postgame_win_factors.dataset import game_from_export
from postgame_win_factors.derived import enrich_team_legacy_derived
from postgame_win_factors.normalize import coerce_int, parse_exact_date

PLAYER_SUM_FIELDS = (
    "seconds_in_combat",
    "seconds_in_respawn",
    "flag_captures",
    "flag_returns",
    "total_damage_on_carrier",
    "total_healing_on_carrier",
    "blocks_travelled",
    "total_kills",
    "total_assists",
    "total_deaths",
    "total_damage",
    "total_healing",
    "total_absorbed",
)

PER_LIFE_FIELDS = ("kills", "assists", "deaths", "damage", "healing", "absorbed", "damage_on_carrier", "healing_on_carrier")


def _find_team_roster(game: dict[str, Any], team: str) -> list[dict[str, Any]]:
    players = game.get("players") or {}
    if not isinstance(players, dict):
        return []
    target = team.upper()
    for key, roster in players.items():
        if str(key).upper() == target and isinstance(roster, list):
            return [p for p in roster if isinstance(p, dict)]
    return []


def _boost_counts(players: list[dict[str, Any]], prefix: str) -> dict[str, float]:
    """Skill/spec boost picks only; base spec is omitted (symmetric in private counted games)."""
    counts: dict[str, float] = {}
    for player in players:
        for attr in ("skill_boost", "spec_boost"):
            val = player.get(attr)
            if val:
                name = f"{prefix}_{attr}_{val}"
                counts[name] = counts.get(name, 0.0) + 1.0
    return counts


def team_feature_vector_from_players(
    players: list[dict[str, Any]],
    *,
    include_boosts: bool = False,
    include_abilities: bool = False,
) -> dict[str, float]:
    """Aggregate roster stats (live game row or career-average row per player)."""
    feats: dict[str, float] = {}
    n = max(len(players), 1)

    for field in PLAYER_SUM_FIELDS:
        total = sum(coerce_int(p.get(field)) for p in players)
        feats[f"sum_{field}"] = float(total)
        feats[f"mean_{field}"] = float(total) / n

    for field in PER_LIFE_FIELDS:
        seg_sum = sum(aggregate_per_life_sums(p, field) for p in players)
        feats[f"sum_{field}_per_life"] = float(seg_sum)

    kills = feats.get("sum_total_kills", 0.0)
    assists = feats.get("sum_total_assists", 0.0)
    deaths = max(feats.get("sum_total_deaths", 0.0), 1.0)
    feats["team_kda"] = (kills + assists) / deaths
    combat = max(feats.get("sum_seconds_in_combat", 0.0), 1.0)
    feats["team_combat_ratio"] = combat / (combat + feats.get("sum_seconds_in_respawn", 0.0))

    if include_boosts:
        feats.update(_boost_counts(players, "team"))
    if include_abilities:
        feats.update(aggregate_team_abilities(players))
    enrich_team_legacy_derived(feats)
    return feats


def team_feature_vector(game: dict[str, Any], team: str) -> dict[str, float]:
    roster = _find_team_roster(game, team)
    return team_feature_vector_from_players(roster)


def diff_team_features(red: dict[str, float], blue: dict[str, float]) -> dict[str, float]:
    """RED − BLUE gaps with the same naming convention as ``game_to_diff_row``."""
    keys = set(red) | set(blue)
    return {f"diff_{key}": red.get(key, 0.0) - blue.get(key, 0.0) for key in keys}


def game_level_objective_features(game: dict[str, Any]) -> dict[str, float]:
    return {
        "red_points": float(coerce_int(game.get("red_points"))),
        "blue_points": float(coerce_int(game.get("blue_points"))),
        "point_margin_red": float(coerce_int(game.get("red_points")) - coerce_int(game.get("blue_points"))),
        "time_left": float(coerce_int(game.get("time_left"))),
        "time_initial": float(coerce_int(game.get("time_initial"))),
    }


NO_MERCY_MARGIN_THRESHOLD = 550.0
DEFAULT_CLOSE_SCORE_MAX = 250.0


def point_margin_abs(game: dict[str, Any]) -> float:
    return float(abs(coerce_int(game.get("red_points")) - coerce_int(game.get("blue_points"))))


def is_no_mercy_blowout(game: dict[str, Any], threshold: float = NO_MERCY_MARGIN_THRESHOLD) -> bool:
    return point_margin_abs(game) > threshold


def is_close_score_game(game: dict[str, Any], max_margin: float = DEFAULT_CLOSE_SCORE_MAX) -> bool:
    return point_margin_abs(game) <= max_margin


def game_to_diff_row(game: dict[str, Any]) -> dict[str, Any] | None:
    winner = str(game.get("winner", "")).upper()
    if winner not in ("RED", "BLUE"):
        return None

    red = team_feature_vector(game, "RED")
    blue = team_feature_vector(game, "BLUE")
    objective = game_level_objective_features(game)

    row: dict[str, Any] = {"red_won": 1 if winner == "RED" else 0}
    dt = parse_exact_date(game)
    row["_exact_date"] = dt.isoformat() if dt else ""

    all_keys = set(red) | set(blue) | set(objective)
    for key in all_keys:
        if key in objective:
            row[key] = objective[key]
        else:
            row[f"diff_{key}"] = red.get(key, 0.0) - blue.get(key, 0.0)

    return row


def build_feature_matrix(
    export_docs: list[dict[str, Any]],
    *,
    no_mercy: bool = True,
    close_score_max: float | None = None,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for doc in export_docs:
        game = game_from_export(doc)
        if game is None:
            continue
        if no_mercy and is_no_mercy_blowout(game):
            continue
        if close_score_max is not None and not is_close_score_game(game, max_margin=close_score_max):
            continue
        row = game_to_diff_row(game)
        if row is not None:
            rows.append(row)
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    # Ability/spec keys vary by roster; absent columns must not become NaN for sklearn.
    numeric = frame.select_dtypes(include="number").columns
    frame[numeric] = frame[numeric].fillna(0.0).replace([float("inf"), float("-inf")], 0.0)
    return frame
