from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import pandas as pd

from balance_win_probability.features import row_features
from balance_win_probability.history import (
    H2H_FEATURE_NAMES,
    H2H_WEIGHTED_FEATURE_NAMES,
    SYNERGY_FEATURE_NAMES,
    RollingHistory,
    sort_docs_chronologically,
)
from balance_win_probability.snapshot import requested_row, star_form_row

STAR_FORM_COLUMNS = (
    "delta_weight_max",
    "abs_delta_weight_max",
    "delta_win_loss_max",
    "delta_net_kd_max",
    "delta_win_loss_mean",
    "delta_net_kd_mean",
)

REQUESTED_COLUMNS = (
    "delta_requested_count",
    "abs_delta_requested_count",
)


@dataclass(frozen=True)
class FeatureSet:
    id: str
    description: str
    build_frame: Callable[[list[dict[str, Any]]], pd.DataFrame]
    column_names: tuple[str, ...] | None = None

    def columns(self, frame: pd.DataFrame) -> list[str]:
        if self.column_names is not None:
            return list(self.column_names)
        exclude = {"team0_won", "_created_at", "balance_id"}
        return [c for c in frame.columns if c not in exclude]


def _base_meta_row(doc: dict[str, Any]) -> dict[str, Any]:
    label = doc.get("label") or {}
    team0_won = label.get("team0_won")
    created = doc.get("created_at")
    return {
        "team0_won": bool(team0_won) if team0_won is not None else False,
        "_created_at": str(created) if created is not None else "",
        "balance_id": str(doc.get("balance_id", "")),
    }


def _weight_delta_row(doc: dict[str, Any]) -> dict[str, float | int | bool | str]:
    full = row_features(doc)
    row = _base_meta_row(doc)
    row["delta_total_weight"] = float(full["delta_total_weight"])
    row["abs_delta_total_weight"] = float(full["abs_delta_total_weight"])
    return row


def build_weight_only(docs: list[dict[str, Any]]) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    rows = [_weight_delta_row(doc) for doc in docs]
    return pd.DataFrame(rows)


def build_form_totals(docs: list[dict[str, Any]]) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    rows: list[dict[str, Any]] = []
    for doc in docs:
        full = row_features(doc)
        row = _base_meta_row(doc)
        for key in (
            "delta_total_weight",
            "abs_delta_total_weight",
            "delta_total_win_loss",
            "delta_total_net_kd_per_game",
        ):
            row[key] = float(full[key])
            row[f"abs_{key}"] = float(abs(float(full[key])))
        rows.append(row)
    return pd.DataFrame(rows)


def _build_with_rolling(
    docs: list[dict[str, Any]],
    *,
    static_fn: Callable[[dict[str, Any]], dict[str, Any]] | None,
    history_fn: Callable[[RollingHistory, dict[str, Any]], dict[str, Any]],
    history_keys: tuple[str, ...],
) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    history = RollingHistory()
    rows: list[dict[str, Any]] = []
    for doc in sort_docs_chronologically(docs):
        row = _base_meta_row(doc)
        if static_fn is not None:
            row.update(static_fn(doc))
        hist = history_fn(history, doc)
        for key in history_keys:
            row[key] = hist[key]
        rows.append(row)
        history.observe(doc)
    return pd.DataFrame(rows)


def build_matchup_history(docs: list[dict[str, Any]]) -> pd.DataFrame:
    return _build_with_rolling(
        docs,
        static_fn=None,
        history_fn=lambda h, d: h.h2h_features(d),
        history_keys=H2H_FEATURE_NAMES,
    )


def build_h2h_weighted(docs: list[dict[str, Any]]) -> pd.DataFrame:
    return _build_with_rolling(
        docs,
        static_fn=None,
        history_fn=lambda h, d: h.h2h_weighted_features(d),
        history_keys=H2H_WEIGHTED_FEATURE_NAMES,
    )


def build_spec_synergy(docs: list[dict[str, Any]]) -> pd.DataFrame:
    return _build_with_rolling(
        docs,
        static_fn=None,
        history_fn=lambda h, d: {k: h.synergy_features(d)[k] for k in SYNERGY_FEATURE_NAMES},
        history_keys=SYNERGY_FEATURE_NAMES,
    )


def build_star_form(docs: list[dict[str, Any]]) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    rows = [{**_base_meta_row(doc), **star_form_row(doc)} for doc in docs]
    return pd.DataFrame(rows)


def build_requested(docs: list[dict[str, Any]]) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    rows = [{**_base_meta_row(doc), **requested_row(doc)} for doc in docs]
    return pd.DataFrame(rows)


WEIGHT_ONLY_COLUMNS = ("delta_total_weight", "abs_delta_total_weight")

FORM_TOTALS_COLUMNS = (
    "delta_total_weight",
    "abs_delta_total_weight",
    "delta_total_win_loss",
    "abs_delta_total_win_loss",
    "delta_total_net_kd_per_game",
    "abs_delta_total_net_kd_per_game",
)

ANALYSES: dict[str, FeatureSet] = {
    "weight_only": FeatureSet(
        id="weight_only",
        description="Team total weight gap only",
        build_frame=build_weight_only,
        column_names=WEIGHT_ONLY_COLUMNS,
    ),
    "form_totals": FeatureSet(
        id="form_totals",
        description="Weight and aggregate form (win/loss, KD) deltas",
        build_frame=build_form_totals,
        column_names=FORM_TOTALS_COLUMNS,
    ),
    "matchup_history": FeatureSet(
        id="matchup_history",
        description="Rolling head-to-head win rates (team0 vs team1 players)",
        build_frame=build_matchup_history,
        column_names=H2H_FEATURE_NAMES,
    ),
    "h2h_weighted": FeatureSet(
        id="h2h_weighted",
        description="H2H weighted by repeat-game count, max edge, favor fraction",
        build_frame=build_h2h_weighted,
        column_names=H2H_WEIGHTED_FEATURE_NAMES,
    ),
    "star_form": FeatureSet(
        id="star_form",
        description="Star/depth form deltas (weight and daily stats max/mean)",
        build_frame=build_star_form,
        column_names=STAR_FORM_COLUMNS,
    ),
    "requested_specs": FeatureSet(
        id="requested_specs",
        description="Count of player-requested spec assignments per team",
        build_frame=build_requested,
        column_names=REQUESTED_COLUMNS,
    ),
    "spec_synergy": FeatureSet(
        id="spec_synergy",
        description="Rolling same-team spec-pair co-win rates",
        build_frame=build_spec_synergy,
        column_names=SYNERGY_FEATURE_NAMES,
    ),
}

ALL_ANALYSIS_IDS: tuple[str, ...] = tuple(ANALYSES.keys())

META_COLUMNS: frozenset[str] = frozenset({"team0_won", "_created_at", "balance_id"})


def combo_slug(family_ids: tuple[str, ...] | list[str]) -> str:
    return "+".join(sorted(family_ids))


def build_family_frames(docs: list[dict[str, Any]]) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    for aid, fs in ANALYSES.items():
        frames[aid] = fs.build_frame(docs)
    return frames


def merge_families(
    frames_by_id: dict[str, pd.DataFrame],
    family_ids: tuple[str, ...],
) -> tuple[pd.DataFrame, list[str]]:
    if not family_ids:
        raise ValueError("family_ids must be non-empty")
    for fid in family_ids:
        if fid not in ANALYSES:
            raise KeyError(f"Unknown analysis family {fid!r}")

    ordered_ids = tuple(sorted(family_ids))
    base_frame = frames_by_id[ordered_ids[0]]
    if base_frame.empty:
        return base_frame.copy(), []

    n_rows = len(base_frame)
    for fid in ordered_ids:
        if len(frames_by_id[fid]) != n_rows:
            raise RuntimeError(
                f"Family {fid!r} has {len(frames_by_id[fid])} rows, expected {n_rows}"
            )

    meta_df = base_frame[list(META_COLUMNS)].copy()
    balance_ids = meta_df["balance_id"].tolist()
    merged = meta_df.set_index("balance_id")
    feature_cols: list[str] = []

    for fid in ordered_ids:
        frame = frames_by_id[fid]
        cols = ANALYSES[fid].columns(frame)
        by_id = frame.set_index("balance_id")
        for col in cols:
            if col in feature_cols:
                existing = merged[col]
                incoming = by_id[col].reindex(balance_ids)
                if not existing.equals(incoming):
                    raise RuntimeError(
                        f"Column {col!r} from {fid!r} disagrees with earlier family"
                    )
                continue
            merged[col] = by_id[col].reindex(balance_ids).values
            feature_cols.append(col)

    return merged.reset_index(), feature_cols
