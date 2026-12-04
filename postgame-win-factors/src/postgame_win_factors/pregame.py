"""Pre-game P(RED wins) from career player averages + trained logistic weights."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from postgame_win_factors.dataset import default_data_path, load_jsonl
from postgame_win_factors.evaluate import default_reports_dir, time_split
from postgame_win_factors.feature_sets import (
    ADDON_ANALYSIS_IDS,
    analyses_for,
    default_addon_reports_dir,
)
from postgame_win_factors.features import (
    build_feature_matrix,
    diff_team_features,
    team_feature_vector_from_players,
)
from postgame_win_factors.balance_input import parse_posted_balance
from postgame_win_factors.player_profile_cache import default_profiles_cache_path, load_or_build_player_profiles
from postgame_win_factors.player_profiles import (
    PlayerProfileStore,
    roster_player_details,
    roster_to_profile_rows,
)


@dataclass(frozen=True)
class LogisticBundle:
    analysis_id: str
    feature_names: tuple[str, ...]
    intercept: float
    coef: np.ndarray
    scaler_mean: np.ndarray
    scaler_scale: np.ndarray

    @classmethod
    def from_pipeline(cls, analysis_id: str, feature_names: list[str], pipe: Pipeline) -> LogisticBundle:
        scaler: StandardScaler = pipe.named_steps["scaler"]
        clf: LogisticRegression = pipe.named_steps["clf"]
        scale = np.asarray(scaler.scale_, dtype=float)
        scale = np.where(scale == 0, 1.0, scale)
        return cls(
            analysis_id=analysis_id,
            feature_names=tuple(feature_names),
            intercept=float(clf.intercept_[0]),
            coef=np.asarray(clf.coef_[0], dtype=float),
            scaler_mean=np.asarray(scaler.mean_, dtype=float),
            scaler_scale=scale,
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "analysis_id": self.analysis_id,
            "model": "logistic_regression_standardized",
            "feature_names": list(self.feature_names),
            "intercept": self.intercept,
            "coef": self.coef.tolist(),
            "scaler_mean": self.scaler_mean.tolist(),
            "scaler_scale": self.scaler_scale.tolist(),
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> LogisticBundle:
        return cls(
            analysis_id=str(data["analysis_id"]),
            feature_names=tuple(data["feature_names"]),
            intercept=float(data["intercept"]),
            coef=np.asarray(data["coef"], dtype=float),
            scaler_mean=np.asarray(data["scaler_mean"], dtype=float),
            scaler_scale=np.asarray(data["scaler_scale"], dtype=float),
        )


def logistic_bundle_from_pipeline(analysis_id: str, feature_names: list[str], pipe: Pipeline) -> LogisticBundle:
    return LogisticBundle.from_pipeline(analysis_id, feature_names, pipe)


def write_logistic_bundle(bundle: LogisticBundle, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(bundle.to_json(), indent=2), encoding="utf-8")


def load_logistic_bundle(path: Path) -> LogisticBundle:
    return LogisticBundle.from_json(json.loads(path.read_text(encoding="utf-8")))


def default_model_path(analysis_id: str, reports_dir: Path | None = None) -> Path:
    reports_dir = reports_dir or reports_dir_for_analysis(analysis_id)
    return reports_dir / analysis_id / "model.json"


def reports_dir_for_analysis(analysis_id: str, reports_dir: Path | None = None) -> Path:
    if reports_dir is not None:
        return reports_dir
    if analysis_id in ADDON_ANALYSIS_IDS:
        return default_addon_reports_dir()
    return default_reports_dir()


def ensure_logistic_bundle(
    analysis_id: str,
    *,
    data_path: Path,
    reports_dir: Path | None,
    no_mercy: bool,
) -> LogisticBundle:
    rdir = reports_dir_for_analysis(analysis_id, reports_dir)
    model_path = default_model_path(analysis_id, rdir)
    if not model_path.is_file():
        train_and_save_bundle(analysis_id, data_path=data_path, reports_dir=rdir, no_mercy=no_mercy)
    return load_logistic_bundle(model_path)


PREDICTION_NOTE = (
    "balance[0]=BLUE, balance[1]=RED per Balancer API. Unknown players use dataset-wide "
    "per-game average stats. Logistic weights were trained on in-match team diffs."
)


def fit_logistic_pipeline(
    frame,
    cols: list[str],
    *,
    train_fraction: float = 0.8,
) -> Pipeline:
    train_df, _ = time_split(frame, train_fraction=train_fraction)
    if train_df["red_won"].nunique() < 2:
        train_df = frame.sort_values("_exact_date").reset_index(drop=True)
    pipe = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=4000, class_weight="balanced")),
        ]
    )
    pipe.fit(train_df[cols].to_numpy(dtype=float), train_df["red_won"].astype(int).to_numpy())
    return pipe


def train_and_save_bundle(
    analysis_id: str,
    *,
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    train_fraction: float = 0.8,
    no_mercy: bool = True,
    close_score_max: float | None = None,
) -> LogisticBundle:
    analyses = analyses_for(no_mercy=no_mercy, close_score_max=close_score_max)
    if analysis_id not in analyses:
        raise KeyError(f"Unknown analysis {analysis_id!r}")
    fs = analyses[analysis_id]
    data_path = data_path or default_data_path()
    reports_dir = reports_dir or default_reports_dir()
    docs = load_jsonl(data_path, valid_only=True)
    frame = fs.build_frame(docs)
    cols = fs.columns(frame)
    pipe = fit_logistic_pipeline(frame, cols, train_fraction=train_fraction)
    bundle = logistic_bundle_from_pipeline(analysis_id, cols, pipe)
    write_logistic_bundle(bundle, reports_dir / analysis_id / "model.json")
    return bundle


@dataclass
class FeatureContribution:
    feature: str
    raw_diff: float
    scaled_diff: float
    coef: float
    logit_contribution: float


@dataclass
class PregamePrediction:
    p_red_win: float
    p_blue_win: float
    logit: float
    diff_features: dict[str, float]
    contributions: list[FeatureContribution]


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def predict_red_win(
    bundle: LogisticBundle,
    diff_features: dict[str, float],
) -> PregamePrediction:
    raw = np.array([float(diff_features.get(name, 0.0)) for name in bundle.feature_names], dtype=float)
    scaled = (raw - bundle.scaler_mean) / bundle.scaler_scale
    contribs: list[FeatureContribution] = []
    logit = bundle.intercept
    for i, name in enumerate(bundle.feature_names):
        part = float(scaled[i] * bundle.coef[i])
        logit += part
        contribs.append(
            FeatureContribution(
                feature=name,
                raw_diff=float(raw[i]),
                scaled_diff=float(scaled[i]),
                coef=float(bundle.coef[i]),
                logit_contribution=part,
            )
        )
    contribs.sort(key=lambda c: abs(c.logit_contribution), reverse=True)
    p_red = _sigmoid(logit)
    return PregamePrediction(
        p_red_win=p_red,
        p_blue_win=1.0 - p_red,
        logit=logit,
        diff_features={name: float(diff_features.get(name, 0.0)) for name in bundle.feature_names},
        contributions=contribs,
    )


def predict_matchup_from_profiles(
    bundle: LogisticBundle,
    red_roster: list[str],
    blue_roster: list[str],
    profiles: PlayerProfileStore,
) -> PregamePrediction:
    """
    Heuristic pre-game score: team stats = mean of each player's career per-game averages,
    then apply the same derived transforms and logistic weights as the post-game analysis.
    """
    red_rows = roster_to_profile_rows(red_roster, profiles)
    blue_rows = roster_to_profile_rows(blue_roster, profiles)
    red_team = team_feature_vector_from_players(red_rows)
    blue_team = team_feature_vector_from_players(blue_rows)
    diff = diff_team_features(red_team, blue_team)
    return predict_red_win(bundle, diff)


def run_local_balance_predictions(
    balance_doc: dict[str, Any],
    analysis_ids: list[str],
    *,
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    profiles_path: Path | None = None,
    no_mercy: bool = True,
    include_off: bool = False,
    rebuild_profiles: bool = False,
    use_profile_cache: bool = True,
) -> dict[str, Any]:
    """Posted balance JSON → profiles from ``data/games.jsonl`` → P(RED wins) per analysis."""
    data_path = data_path or default_data_path()
    cache_path = profiles_path or default_profiles_cache_path()
    red, blue, profile_before, balance_meta = parse_posted_balance(balance_doc, include_off=include_off)
    profiles, profiles_source = load_or_build_player_profiles(
        data_path=data_path,
        no_mercy=no_mercy,
        before=profile_before,
        cache_path=cache_path,
        rebuild=rebuild_profiles,
        use_cache=use_profile_cache,
    )

    predictions: dict[str, Any] = {}
    for analysis_id in analysis_ids:
        bundle = ensure_logistic_bundle(analysis_id, data_path=data_path, reports_dir=reports_dir, no_mercy=no_mercy)
        pred = predict_matchup_from_profiles(bundle, red, blue, profiles)
        predictions[analysis_id] = {
            "analysis_id": bundle.analysis_id,
            **prediction_to_dict(pred),
        }

    return {
        "analysis_ids": list(analysis_ids),
        "balance": balance_meta,
        "red_roster": red,
        "blue_roster": blue,
        "profile_cutoff": profile_before.isoformat() if profile_before else None,
        "players": {
            "RED": roster_player_details(red, profiles),
            "BLUE": roster_player_details(blue, profiles),
        },
        "player_profiles_source": profiles_source,
        "player_profiles_cache": str(cache_path.resolve()),
        "predictions": predictions,
        "note": PREDICTION_NOTE,
    }


def run_local_balance_prediction(
    balance_doc: dict[str, Any],
    *,
    analysis_id: str = "derived_legacy_kda_dhp",
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    profiles_path: Path | None = None,
    no_mercy: bool = True,
    include_off: bool = False,
    rebuild_profiles: bool = False,
    use_profile_cache: bool = True,
) -> dict[str, Any]:
    """Single analysis_id variant of :func:`run_local_balance_predictions`."""
    multi = run_local_balance_predictions(
        balance_doc,
        [analysis_id],
        data_path=data_path,
        reports_dir=reports_dir,
        profiles_path=profiles_path,
        no_mercy=no_mercy,
        include_off=include_off,
        rebuild_profiles=rebuild_profiles,
        use_profile_cache=use_profile_cache,
    )
    block = multi["predictions"][analysis_id]
    return {
        "analysis_id": block["analysis_id"],
        "balance": multi["balance"],
        "red_roster": multi["red_roster"],
        "blue_roster": multi["blue_roster"],
        "profile_cutoff": multi["profile_cutoff"],
        "players": multi["players"],
        "player_profiles_source": multi["player_profiles_source"],
        "player_profiles_cache": multi["player_profiles_cache"],
        "note": multi["note"],
        **{k: v for k, v in block.items() if k != "analysis_id"},
    }


def prediction_to_dict(pred: PregamePrediction) -> dict[str, Any]:
    return {
        "p_red_win": round(pred.p_red_win, 4),
        "p_blue_win": round(pred.p_blue_win, 4),
        "logit": round(pred.logit, 4),
        "features": {k: round(v, 4) for k, v in pred.diff_features.items()},
        "contributions": [
            {
                "feature": c.feature,
                "raw_diff": round(c.raw_diff, 4),
                "scaled_diff": round(c.scaled_diff, 4),
                "coef": round(c.coef, 4),
                "logit_contribution": round(c.logit_contribution, 4),
            }
            for c in pred.contributions
        ],
    }
