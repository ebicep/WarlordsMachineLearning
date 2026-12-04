from __future__ import annotations

import argparse
import json
from pathlib import Path

from balance_win_probability.dataset import default_data_path, load_jsonl
from balance_win_probability.evaluate import (
    default_reports_dir,
    feature_columns,
    run_logistic_eval,
    write_metrics,
)
from balance_win_probability.features import build_feature_matrix


def run_train(
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    train_fraction: float = 0.8,
) -> dict:
    data_path = data_path or default_data_path()
    reports_dir = reports_dir or default_reports_dir()

    docs = load_jsonl(data_path, valid_only=True)
    frame = build_feature_matrix(docs)
    if frame.empty:
        raise RuntimeError(f"No valid rows in {data_path}")

    cols = feature_columns(frame)
    metrics = run_logistic_eval(
        frame,
        cols,
        train_fraction=train_fraction,
        data_path=data_path,
        analysis_id="wide_baseline",
    )
    out_path = reports_dir / "metrics.json"
    write_metrics(metrics, out_path)
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Train baseline win-probability model from data/balances.jsonl")
    parser.add_argument("--data", type=Path, default=None, help="Path to balances.jsonl")
    parser.add_argument("--reports", type=Path, default=None, help="Directory for metrics.json")
    parser.add_argument("--train-fraction", type=float, default=0.8)
    args = parser.parse_args()

    metrics = run_train(
        data_path=args.data,
        reports_dir=args.reports,
        train_fraction=args.train_fraction,
    )
    print(json.dumps({k: v for k, v in metrics.items() if k != "calibration_bins"}, indent=2))
    print(f"Full metrics (with calibration): {metrics['metrics_path']}")


if __name__ == "__main__":
    main()
