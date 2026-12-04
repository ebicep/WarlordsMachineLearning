from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss

from balance_win_probability.dataset import default_data_path, load_jsonl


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
    ordered = frame.sort_values("_created_at").reset_index(drop=True)
    if len(ordered) < 2:
        return ordered, ordered.iloc[0:0]
    split_idx = max(1, int(len(ordered) * train_fraction))
    if split_idx >= len(ordered):
        split_idx = len(ordered) - 1
    return ordered.iloc[:split_idx], ordered.iloc[split_idx:]


def feature_columns(frame: pd.DataFrame, exclude: set[str] | None = None) -> list[str]:
    base_exclude = {"team0_won", "_created_at", "balance_id"}
    if exclude:
        base_exclude = base_exclude | exclude
    return [c for c in frame.columns if c not in base_exclude]


def run_logistic_eval(
    frame: pd.DataFrame,
    cols: list[str],
    *,
    train_fraction: float = 0.8,
    data_path: Path | str | None = None,
    analysis_id: str | None = None,
    top_coef_n: int = 15,
    test_filter: Callable[[pd.DataFrame], pd.Series] | None = None,
) -> dict[str, Any]:
    if frame.empty:
        raise RuntimeError("Feature frame is empty")

    train_df, test_df = time_split(frame, train_fraction=train_fraction)
    in_sample_only = False
    if train_df["team0_won"].nunique() < 2:
        train_df = frame.sort_values("_created_at").reset_index(drop=True)
        test_df = train_df
        in_sample_only = True

    x_train = train_df[cols].to_numpy(dtype=float)
    y_train = train_df["team0_won"].astype(int).to_numpy()
    test_df_eval = test_df
    if test_filter is not None and len(test_df) > 0:
        include = test_filter(test_df)
        test_df_eval = test_df.loc[include]
    if test_df_eval.empty and len(test_df) > 0:
        test_df_eval = test_df

    x_test = test_df_eval[cols].to_numpy(dtype=float)
    y_test = test_df_eval["team0_won"].astype(int).to_numpy()

    model = LogisticRegression(max_iter=2000, class_weight="balanced")
    model.fit(x_train, y_train)

    metrics: dict[str, Any] = {
        "analysis_id": analysis_id,
        "rows_total": len(frame),
        "rows_train": len(train_df),
        "rows_test": len(test_df_eval),
        "rows_test_full_split": len(test_df),
        "in_sample_only": in_sample_only,
        "feature_count": len(cols),
        "train_fraction": train_fraction,
    }
    if data_path is not None:
        metrics["data_path"] = str(data_path)

    if len(test_df) > 0 and not in_sample_only:
        prob = model.predict_proba(x_test)[:, 1]
        pred = (prob >= 0.5).astype(int)
        metrics["test_accuracy"] = float(accuracy_score(y_test, pred))
        metrics["test_brier"] = float(brier_score_loss(y_test, prob))
        metrics["test_log_loss"] = float(log_loss(y_test, prob))
        metrics["calibration_bins"] = calibration_bins(y_test, prob)
    else:
        metrics["note"] = "Test split empty or single class; metrics on train only."
        prob = model.predict_proba(x_train)[:, 1]
        pred = (prob >= 0.5).astype(int)
        metrics["train_accuracy"] = float(accuracy_score(y_train, pred))
        metrics["train_brier"] = float(brier_score_loss(y_train, prob))

    coef = sorted(
        zip(cols, model.coef_[0].tolist()),
        key=lambda item: abs(item[1]),
        reverse=True,
    )
    metrics["top_coefficients"] = [{"feature": name, "coef": coef_val} for name, coef_val in coef[:top_coef_n]]
    metrics["feature_names"] = cols
    return metrics


def write_metrics(metrics: dict[str, Any], out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    metrics["metrics_path"] = str(out_path)
    return out_path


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
    write_metrics(metrics, out_path)
    return metrics
