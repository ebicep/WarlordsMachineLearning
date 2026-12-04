from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, brier_score_loss, roc_auc_score

from balance_win_probability.dataset import default_data_path, load_jsonl
from balance_win_probability.evaluate import (
    default_reports_dir,
    feature_columns,
    run_logistic_eval,
    time_split,
)
from balance_win_probability.feature_sets import ALL_ANALYSIS_IDS, ANALYSES, build_h2h_weighted
from balance_win_probability.features import build_feature_matrix


def default_diagnostics_dir() -> Path:
    return default_reports_dir() / "diagnostics"


def _auc_safe(y: np.ndarray, x: np.ndarray) -> float | None:
    if len(y) < 2 or np.std(x) < 1e-12 or len(np.unique(y)) < 2:
        return None
    try:
        return float(roc_auc_score(y, x))
    except ValueError:
        return None


def univariate_auc_report(docs: list[dict[str, Any]]) -> dict[str, Any]:
    frame = build_feature_matrix(docs)
    if frame.empty:
        return {"features": []}

    cols = feature_columns(frame)
    y = frame["team0_won"].astype(int).to_numpy()

    extra_frames: list[tuple[str, pd.DataFrame]] = []
    for aid, fs in ANALYSES.items():
        extra_frames.append((aid, fs.build_frame(docs)))

    candidates: dict[str, np.ndarray] = {c: frame[c].to_numpy(dtype=float) for c in cols}
    for prefix, ef in extra_frames:
        exc = {"team0_won", "_created_at", "balance_id"}
        for c in ef.columns:
            if c in exc:
                continue
            candidates[f"{prefix}.{c}"] = ef[c].to_numpy(dtype=float)

    rows: list[dict[str, Any]] = []
    for name, x in candidates.items():
        auc = _auc_safe(y, x)
        if auc is None:
            continue
        rows.append(
            {
                "feature": name,
                "auc": auc,
                "auc_margin_vs_chance": abs(auc - 0.5),
                "pearson_with_label": float(np.corrcoef(x, y)[0, 1]) if np.std(x) > 1e-12 else 0.0,
            }
        )

    rows.sort(key=lambda r: -r["auc_margin_vs_chance"])
    return {
        "rows_total": len(frame),
        "team0_win_rate": float(y.mean()),
        "features": rows[:40],
        "features_all_count": len(rows),
    }


def bootstrap_analysis_metrics(
    docs: list[dict[str, Any]],
    *,
    n_bootstrap: int = 500,
    train_fraction: float = 0.8,
    random_state: int = 42,
) -> dict[str, Any]:
    rng = np.random.default_rng(random_state)
    out: dict[str, Any] = {"n_bootstrap": n_bootstrap, "analyses": []}

    for aid in ALL_ANALYSIS_IDS:
        fs = ANALYSES[aid]
        frame = fs.build_frame(docs)
        if frame.empty:
            continue
        cols = fs.columns(frame)
        train_df, test_df = time_split(frame, train_fraction=train_fraction)
        if len(test_df) < 5 or train_df["team0_won"].nunique() < 2:
            continue

        x_train = train_df[cols].to_numpy(dtype=float)
        y_train = train_df["team0_won"].astype(int).to_numpy()
        x_test = test_df[cols].to_numpy(dtype=float)
        y_test = test_df["team0_won"].astype(int).to_numpy()

        from sklearn.linear_model import LogisticRegression

        model = LogisticRegression(max_iter=2000, class_weight="balanced")
        model.fit(x_train, y_train)
        prob = model.predict_proba(x_test)[:, 1]

        acc_samples: list[float] = []
        brier_samples: list[float] = []
        n = len(y_test)
        for _ in range(n_bootstrap):
            idx = rng.integers(0, n, size=n)
            y_b = y_test[idx]
            p_b = prob[idx]
            pred_b = (p_b >= 0.5).astype(int)
            acc_samples.append(float(accuracy_score(y_b, pred_b)))
            brier_samples.append(float(brier_score_loss(y_b, p_b)))

        acc_arr = np.array(acc_samples)
        brier_arr = np.array(brier_samples)
        out["analyses"].append(
            {
                "analysis_id": aid,
                "test_rows": n,
                "accuracy_mean": float(acc_arr.mean()),
                "accuracy_ci95": [float(np.percentile(acc_arr, 2.5)), float(np.percentile(acc_arr, 97.5))],
                "brier_mean": float(brier_arr.mean()),
                "brier_ci95": [float(np.percentile(brier_arr, 2.5)), float(np.percentile(brier_arr, 97.5))],
                "constant_050_brier": 0.25,
            }
        )
    return out


def h2h_slice_report(
    docs: list[dict[str, Any]],
    *,
    train_fraction: float = 0.8,
    min_max_games: int = 3,
) -> dict[str, Any]:
    """Evaluate matchup analyses on test rows with substantial H2H support."""
    h2w = build_h2h_weighted(docs)
    if h2w.empty:
        return {"slices": []}

    _, test_df = time_split(h2w, train_fraction=train_fraction)
    slice_mask = test_df["h2h_max_games_support"] >= float(min_max_games)

    support_by_id = h2w.set_index("balance_id")["h2h_max_games_support"]

    def test_filter(frame: pd.DataFrame) -> pd.Series:
        support = frame["balance_id"].map(support_by_id).fillna(0)
        return support >= float(min_max_games)

    results: list[dict[str, Any]] = []
    for aid in ("matchup_history", "h2h_weighted"):
        fs = ANALYSES[aid]
        eval_frame = fs.build_frame(docs)
        cols = fs.columns(eval_frame)
        metrics = run_logistic_eval(
            eval_frame,
            cols,
            train_fraction=train_fraction,
            analysis_id=f"{aid}_slice_max_games_ge_{min_max_games}",
            test_filter=test_filter,
        )
        metrics["slice_min_max_games"] = min_max_games
        results.append(metrics)

    return {
        "slice_min_max_games": min_max_games,
        "test_rows_total": int(len(test_df)),
        "slice_test_rows": int(slice_mask.sum()),
        "analyses": results,
    }


def run_diagnostics(
    *,
    data_path: Path | None = None,
    out_dir: Path | None = None,
    train_fraction: float = 0.8,
    n_bootstrap: int = 500,
) -> dict[str, Any]:
    data_path = data_path or default_data_path()
    out_dir = out_dir or default_diagnostics_dir()
    out_dir.mkdir(parents=True, exist_ok=True)

    docs = load_jsonl(data_path, valid_only=True)
    summary: dict[str, Any] = {"data_path": str(data_path), "outputs": {}}

    auc = univariate_auc_report(docs)
    auc_path = out_dir / "univariate_auc.json"
    auc_path.write_text(json.dumps(auc, indent=2), encoding="utf-8")
    summary["outputs"]["univariate_auc"] = str(auc_path)

    boot = bootstrap_analysis_metrics(docs, n_bootstrap=n_bootstrap, train_fraction=train_fraction)
    boot_path = out_dir / "bootstrap_analyses.json"
    boot_path.write_text(json.dumps(boot, indent=2), encoding="utf-8")
    summary["outputs"]["bootstrap_analyses"] = str(boot_path)

    slices = h2h_slice_report(docs, train_fraction=train_fraction, min_max_games=3)
    slice_path = out_dir / "h2h_slices.json"
    slice_path.write_text(json.dumps(slices, indent=2), encoding="utf-8")
    summary["outputs"]["h2h_slices"] = str(slice_path)

    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    summary["summary_path"] = str(summary_path)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Univariate AUC, bootstrap CIs, and H2H slice diagnostics")
    parser.add_argument("--data", type=Path, default=None, help="Path to balances.jsonl")
    parser.add_argument("--out", type=Path, default=None, help="Output directory (default reports/diagnostics)")
    parser.add_argument("--train-fraction", type=float, default=0.8)
    parser.add_argument("--bootstrap", type=int, default=500, help="Bootstrap replicates")
    args = parser.parse_args()

    summary = run_diagnostics(
        data_path=args.data,
        out_dir=args.out,
        train_fraction=args.train_fraction,
        n_bootstrap=args.bootstrap,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
