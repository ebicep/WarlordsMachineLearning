"""Legacy warlords2-comp-game-features style team aggregates (game-level, not player win-rate)."""

from __future__ import annotations


def enrich_team_legacy_derived(feats: dict[str, float]) -> None:
    """
    Mirror legacy ``data_frame_operations`` composites on team totals/means.

    Legacy player rows used career averages of per-game stats; here we use
    team sums/means from one game, then game_to_diff_row emits RED − BLUE.
    """
    deaths = feats.get("sum_total_deaths", 0.0)
    respawn_secs = max(feats.get("sum_seconds_in_respawn", 0.0), 1.0)
    feats["average_respawn_time"] = deaths / respawn_secs

    feats["average_dhp"] = (
        feats.get("sum_total_damage", 0.0)
        + feats.get("sum_total_healing", 0.0)
        + feats.get("sum_total_absorbed", 0.0)
    ) / 3.0

    kills = feats.get("sum_total_kills", 0.0)
    assists = feats.get("sum_total_assists", 0.0)
    feats["ka"] = kills + assists

    feats["seconds_in_combat_average"] = feats.get("mean_seconds_in_combat", 0.0)
    feats["seconds_in_respawn_average"] = feats.get("mean_seconds_in_respawn", 0.0)

    feats["flag_captures_average"] = feats.get("mean_flag_captures", 0.0)
    feats["flag_returns_average"] = feats.get("mean_flag_returns", 0.0)
    feats["total_kills_average"] = feats.get("mean_total_kills", 0.0)
    feats["total_assists_average"] = feats.get("mean_total_assists", 0.0)
    feats["total_deaths_average"] = feats.get("mean_total_deaths", 0.0)
    deaths_mean = max(feats.get("total_deaths_average", 0.0), 1.0)
    feats["average_kda"] = (
        feats.get("total_kills_average", 0.0) + feats.get("total_assists_average", 0.0)
    ) / deaths_mean
    feats["total_damage_average"] = feats.get("mean_total_damage", 0.0)
    feats["total_healing_average"] = feats.get("mean_total_healing", 0.0)
    feats["total_absorbed_average"] = feats.get("mean_total_absorbed", 0.0)
    feats["total_damage_on_carrier_average"] = feats.get("mean_total_damage_on_carrier", 0.0)
    feats["total_healing_on_carrier_average"] = feats.get("mean_total_healing_on_carrier", 0.0)
    feats["blocks_travelled_average"] = feats.get("mean_blocks_travelled", 0.0)
