from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline

from postgame_win_factors.dataset import default_data_path, load_jsonl


def default_reports_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "reports"


def calibration_bins(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10) -> list[dict[str, float]]:
    bins: list[dict[str, float]] = []
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    for i in range(n_bins):
        low, high = edges[i], edges[i + 1]
        mask = (y_prob >= low) & (y_prob < high if i < n_bins - 1 else y_prob <= high)
        count = int(mask.sum())
        if count == 0:
            continue
        bins.append(
            {
                "bin_low": float(low),
                "bin_high": float(high),
                "count": count,
                "mean_predicted": float(y_prob[mask].mean()),
                "mean_actual": float(y_true[mask].mean()),
            }
        )
    return bins


def time_split(frame: pd.DataFrame, train_fraction: float = 0.8) -> tuple[pd.DataFrame, pd.DataFrame]:
    ordered = frame.sort_values("_exact_date").reset_index(drop=True)
    if len(ordered) < 2:
        return ordered, ordered.iloc[0:0]
    split_idx = max(1, int(len(ordered) * train_fraction))
    if split_idx >= len(ordered):
        split_idx = len(ordered) - 1
    return ordered.iloc[:split_idx], ordered.iloc[split_idx:]


def feature_columns(frame: pd.DataFrame, exclude: set[str] | None = None) -> list[str]:
    base_exclude = {"red_won", "_exact_date"}
    if exclude:
        base_exclude = base_exclude | exclude
    cols = [c for c in frame.columns if c not in base_exclude and pd.api.types.is_numeric_dtype(frame[c])]

    def _keep(name: str) -> bool:
        if name.startswith("diff_ability_"):
            return False
        if name.startswith("diff_team_skill_boost_") or name.startswith("diff_team_spec_boost_"):
            return False
        if name.startswith("diff_team_spec_"):
            return False
        return True

    from postgame_win_factors.feature_sets import is_excluded_column

    return [c for c in cols if _keep(str(c)) and not is_excluded_column(str(c))]


def run_logistic_eval(
    frame: pd.DataFrame,
    cols: list[str],
    *,
    train_fraction: float = 0.8,
    data_path: Path | str | None = None,
    analysis_id: str | None = None,
    top_coef_n: int = 20,
) -> dict[str, Any]:
    if frame.empty:
        raise RuntimeError("Feature frame is empty")

    train_df, test_df = time_split(frame, train_fraction=train_fraction)
    in_sample_only = False
    if train_df["red_won"].nunique() < 2:
        train_df = frame.sort_values("_exact_date").reset_index(drop=True)
        test_df = train_df
        in_sample_only = True

    x_train = train_df[cols].to_numpy(dtype=float)
    y_train = train_df["red_won"].astype(int).to_numpy()
    x_test = test_df[cols].to_numpy(dtype=float) if len(test_df) else x_train
    y_test = test_df["red_won"].astype(int).to_numpy() if len(test_df) else y_train

    pipe = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=4000, class_weight="balanced")),
        ]
    )
    pipe.fit(x_train, y_train)

    metrics: dict[str, Any] = {
        "analysis_id": analysis_id,
        "rows_total": len(frame),
        "rows_train": len(train_df),
        "rows_test": len(test_df),
        "in_sample_only": in_sample_only,
        "feature_count": len(cols),
        "train_fraction": train_fraction,
        "model": "logistic_regression",
    }
    if data_path is not None:
        metrics["data_path"] = str(data_path)

    eval_x, eval_y = (x_test, y_test) if len(test_df) > 0 and not in_sample_only else (x_train, y_train)
    prob = pipe.predict_proba(eval_x)[:, 1]
    pred = (prob >= 0.5).astype(int)
    prefix = "test" if len(test_df) > 0 and not in_sample_only else "train"
    metrics[f"{prefix}_accuracy"] = float(accuracy_score(eval_y, pred))
    metrics[f"{prefix}_brier"] = float(brier_score_loss(eval_y, prob))
    if len(np.unique(eval_y)) > 1:
        metrics[f"{prefix}_roc_auc"] = float(roc_auc_score(eval_y, prob))
    metrics["calibration_bins"] = calibration_bins(eval_y, prob)

    coefs = pipe.named_steps["clf"].coef_[0]
    coef = sorted(zip(cols, coefs.tolist()), key=lambda item: abs(item[1]), reverse=True)
    metrics["top_coefficients"] = [{"feature": name, "coef": coef_val} for name, coef_val in coef[:top_coef_n]]
    metrics["feature_names"] = cols
    metrics["_pipeline"] = pipe
    return metrics


def run_hgb_eval(
    frame: pd.DataFrame,
    cols: list[str],
    *,
    train_fraction: float = 0.8,
    top_n: int = 20,
) -> dict[str, Any]:
    train_df, test_df = time_split(frame, train_fraction=train_fraction)
    if train_df["red_won"].nunique() < 2:
        train_df = frame
        test_df = frame.iloc[0:0]

    x_train = train_df[cols].to_numpy(dtype=float)
    y_train = train_df["red_won"].astype(int).to_numpy()

    model = HistGradientBoostingClassifier(max_depth=6, learning_rate=0.08, max_iter=200, random_state=42)
    model.fit(x_train, y_train)

    result: dict[str, Any] = {"model": "hist_gradient_boosting"}
    if len(test_df) > 0 and test_df["red_won"].nunique() > 1:
        x_test = test_df[cols].to_numpy(dtype=float)
        y_test = test_df["red_won"].astype(int).to_numpy()
        prob = model.predict_proba(x_test)[:, 1]
        pred = (prob >= 0.5).astype(int)
        result["test_accuracy"] = float(accuracy_score(y_test, pred))
        result["test_brier"] = float(brier_score_loss(y_test, prob))
        result["test_roc_auc"] = float(roc_auc_score(y_test, prob))

        perm = permutation_importance(model, x_test, y_test, n_repeats=8, random_state=42, n_jobs=1)
        ranked = sorted(
            zip(cols, perm.importances_mean.tolist()),
            key=lambda item: abs(item[1]),
            reverse=True,
        )
        result["permutation_importance"] = [
            {"feature": name, "importance_mean": float(val)} for name, val in ranked[:top_n]
        ]
    return result


def write_metrics(metrics: dict[str, Any], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    metrics["metrics_path"] = str(out_path)
    return out_path


def write_top_factors_md(metrics: dict[str, Any], hgb: dict[str, Any], out_path: Path) -> None:
    lines = ["# Top post-game win factors", ""]
    lines.append("Positive logistic coefficient → higher RED−BLUE gap correlates with RED winning.")
    lines.append("")
    lines.append("## Logistic regression (standardized)")
    lines.append("")
    for item in metrics.get("top_coefficients") or []:
        lines.append(f"- `{item['feature']}`: {item['coef']:.4f}")
    lines.append("")
    lines.append("## HistGradientBoosting permutation importance (holdout)")
    lines.append("")
    for item in hgb.get("permutation_importance") or []:
        lines.append(f"- `{item['feature']}`: {item['importance_mean']:.4f}")
    lines.append("")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")


def run_analysis(
    analysis_id: str,
    build_frame: Callable[[list[dict[str, Any]]], pd.DataFrame],
    column_fn: Callable[[pd.DataFrame], list[str]],
    *,
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    train_fraction: float = 0.8,
) -> dict[str, Any]:
    data_path = data_path or default_data_path()
    reports_dir = reports_dir or default_reports_dir()

    docs = load_jsonl(data_path, valid_only=True)
    frame = build_frame(docs)
    if frame.empty:
        raise RuntimeError(f"No valid rows in {data_path}")

    cols = column_fn(frame)
    metrics = run_logistic_eval(
        frame,
        cols,
        train_fraction=train_fraction,
        data_path=data_path,
        analysis_id=analysis_id,
    )
    out_path = reports_dir / analysis_id / "metrics.json"
    pipe = metrics.pop("_pipeline", None)
    write_metrics(metrics, out_path)
    if pipe is not None and analysis_id:
        from postgame_win_factors.pregame import logistic_bundle_from_pipeline, write_logistic_bundle

        bundle = logistic_bundle_from_pipeline(analysis_id, cols, pipe)
        write_logistic_bundle(bundle, reports_dir / analysis_id / "model.json")
    return metrics
