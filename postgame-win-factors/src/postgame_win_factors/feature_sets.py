from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from postgame_win_factors.evaluate import feature_columns
from postgame_win_factors.features import build_feature_matrix


@dataclass(frozen=True)
class FeatureSet:
    build_frame: Callable[[list[dict[str, Any]]], pd.DataFrame]
    columns: Callable[[pd.DataFrame], list[str]]


def _build(no_mercy: bool = True, close_score_max: float | None = None) -> Callable[[list[dict[str, Any]]], pd.DataFrame]:
    def inner(docs: list[dict[str, Any]]) -> pd.DataFrame:
        return build_feature_matrix(docs, no_mercy=no_mercy, close_score_max=close_score_max)

    return inner


# Scoreboard, flag objective, and clock columns omitted from all models.
_EXCLUDED_EXACT = frozenset(
    {"point_margin_red", "red_points", "blue_points", "time_left", "time_initial"}
)
_EXCLUDED_SUBSTRINGS = ("flag_capture", "flag_return")


def is_excluded_column(name: str) -> bool:
    col = str(name)
    if col in _EXCLUDED_EXACT:
        return True
    low = col.lower()
    return any(token in low for token in _EXCLUDED_SUBSTRINGS)


def is_point_related_column(name: str) -> bool:
    """Score columns only (subset of :func:`is_excluded_column`)."""
    return str(name) in frozenset({"point_margin_red", "red_points", "blue_points"})


def exclude_model_columns(columns: list[str]) -> list[str]:
    return [c for c in columns if not is_excluded_column(c)]


def combat_columns(frame: pd.DataFrame) -> list[str]:
    keep_prefixes = ("diff_sum_total_", "diff_sum_seconds_", "diff_mean_total_", "diff_mean_seconds_", "diff_team_kda", "diff_team_combat")
    keep = [c for c in frame.columns if any(str(c).startswith(p) for p in keep_prefixes)]
    keep += [c for c in frame.columns if str(c).startswith("diff_sum_kills") or str(c).startswith("diff_sum_damage")]
    cols = [c for c in keep if c in frame.columns and c not in {"red_won", "_exact_date"}]
    return exclude_model_columns(cols)


def carrier_objective_columns(frame: pd.DataFrame) -> list[str]:
    prefixes = (
        "diff_sum_total_damage_on_carrier",
        "diff_sum_total_healing_on_carrier",
        "diff_sum_damage_on_carrier",
        "diff_sum_healing_on_carrier",
        "diff_total_damage_on_carrier_average",
        "diff_total_healing_on_carrier_average",
        "diff_mean_total_damage_on_carrier",
        "diff_mean_total_healing_on_carrier",
    )
    cols = [c for c in frame.columns if any(str(c).startswith(p) for p in prefixes)]
    numeric = [c for c in cols if pd.api.types.is_numeric_dtype(frame[c])]
    return exclude_model_columns(numeric)


# Legacy ``drop_correlated + average_respawn_time_kda + average_dhp`` style bundle (no raw score columns).
DERIVED_LEGACY_KDA_DHP: tuple[str, ...] = (
    "diff_team_kda",
    "diff_average_dhp",
    "diff_total_healing_on_carrier_average",
    "diff_total_damage_on_carrier_average",
    "diff_average_respawn_time",
    "diff_seconds_in_combat_average",
)

DERIVED_LEGACY_BROAD: tuple[str, ...] = (
    "diff_average_respawn_time",
    "diff_total_kills_average",
    "diff_total_assists_average",
    "diff_total_damage_average",
    "diff_total_healing_average",
    "diff_total_absorbed_average",
    "diff_total_damage_on_carrier_average",
    "diff_total_healing_on_carrier_average",
    "diff_seconds_in_combat_average",
)


def _pick(frame: pd.DataFrame, names: tuple[str, ...]) -> list[str]:
    return [c for c in names if c in frame.columns]


def derived_legacy_kda_dhp_columns(frame: pd.DataFrame) -> list[str]:
    return _pick(frame, DERIVED_LEGACY_KDA_DHP)


def derived_legacy_broad_columns(frame: pd.DataFrame) -> list[str]:
    return _pick(frame, DERIVED_LEGACY_BROAD)


# Addon: D/H/P and K/A/D team means (no composite average_dhp or team_kda).
DERIVED_DPH_KDA_SEPARATED: tuple[str, ...] = (
    "diff_total_damage_average",
    "diff_total_healing_average",
    "diff_total_absorbed_average",
    "diff_total_kills_average",
    "diff_total_assists_average",
    "diff_total_deaths_average",
    "diff_average_respawn_time",
    "diff_total_damage_on_carrier_average",
    "diff_total_healing_on_carrier_average",
    "diff_seconds_in_combat_average",
)

DERIVED_RESPAWN_DHP_KDA_CARRIER: tuple[str, ...] = (
    "diff_average_respawn_time",
    "diff_average_dhp",
    "diff_average_kda",
    "diff_total_damage_on_carrier_average",
    "diff_total_healing_on_carrier_average",
    "diff_seconds_in_combat_average",
)

ADDON_ANALYSIS_IDS: tuple[str, ...] = (
    "derived_dph_kda_separated",
    "derived_respawn_dhp_kda_carrier",
)


def derived_dph_kda_separated_columns(frame: pd.DataFrame) -> list[str]:
    return _pick(frame, DERIVED_DPH_KDA_SEPARATED)


def derived_respawn_dhp_kda_carrier_columns(frame: pd.DataFrame) -> list[str]:
    return _pick(frame, DERIVED_RESPAWN_DHP_KDA_CARRIER)


def analyses_for(*, no_mercy: bool = True, close_score_max: float | None = None) -> dict[str, FeatureSet]:
    build = _build(no_mercy, close_score_max)
    return {
        "combat_totals": FeatureSet(build, combat_columns),
        "carrier_objective": FeatureSet(build, carrier_objective_columns),
        "derived_legacy_kda_dhp": FeatureSet(build, derived_legacy_kda_dhp_columns),
        "derived_legacy_broad": FeatureSet(build, derived_legacy_broad_columns),
        "wide_baseline": FeatureSet(build, feature_columns),
    }


def analyses_addon(*, no_mercy: bool = True, close_score_max: float | None = None) -> dict[str, FeatureSet]:
    """Extra feature bundles; does not include ``carrier_objective`` or core legacy IDs."""
    build = _build(no_mercy, close_score_max)
    return {
        "derived_dph_kda_separated": FeatureSet(build, derived_dph_kda_separated_columns),
        "derived_respawn_dhp_kda_carrier": FeatureSet(build, derived_respawn_dhp_kda_carrier_columns),
    }


def default_addon_reports_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "reports" / "addon"


ANALYSES: dict[str, FeatureSet] = analyses_for(no_mercy=True)

ALL_ANALYSIS_IDS: tuple[str, ...] = tuple(k for k in ANALYSES if k != "wide_baseline")
