from __future__ import annotations

import argparse
import json
from pathlib import Path

from postgame_win_factors.dataset import default_data_path, load_jsonl
from postgame_win_factors.evaluate import (
    default_reports_dir,
    feature_columns,
    run_hgb_eval,
    run_logistic_eval,
    write_metrics,
    write_top_factors_md,
)
from postgame_win_factors.features import build_feature_matrix


def run_train(
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    train_fraction: float = 0.8,
    *,
    no_mercy: bool = True,
    close_score_max: float | None = None,
) -> dict:
    data_path = data_path or default_data_path()
    reports_dir = reports_dir or default_reports_dir()

    docs = load_jsonl(data_path, valid_only=True)
    frame = build_feature_matrix(docs, no_mercy=no_mercy, close_score_max=close_score_max)
    if frame.empty:
        raise RuntimeError(f"No valid rows in {data_path}")

    cols = feature_columns(frame)
    logistic = run_logistic_eval(
        frame,
        cols,
        train_fraction=train_fraction,
        data_path=data_path,
        analysis_id="wide_baseline",
    )
    hgb = run_hgb_eval(frame, cols, train_fraction=train_fraction)
    logistic.pop("_pipeline", None)
    metrics = {
        **logistic,
        "hgb": hgb,
        "no_mercy_filter": no_mercy,
        "close_score_max": close_score_max,
    }

    write_metrics(metrics, reports_dir / "metrics.json")
    write_top_factors_md(logistic, hgb, reports_dir / "top_factors.md")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Train post-game win factor models from data/games.jsonl")
    parser.add_argument("--data", type=Path, default=None)
    parser.add_argument("--reports", type=Path, default=None)
    parser.add_argument("--train-fraction", type=float, default=0.8)
    parser.add_argument(
        "--include-mercy",
        action="store_true",
        help="Include no-mercy blowouts (|point margin| > 550); default is to exclude them",
    )
    parser.add_argument(
        "--close-score-max",
        type=float,
        default=None,
        metavar="POINTS",
        help="Keep only games with |red_points - blue_points| <= POINTS (e.g. 250 for close games)",
    )
    args = parser.parse_args()

    metrics = run_train(
        data_path=args.data,
        reports_dir=args.reports,
        train_fraction=args.train_fraction,
        no_mercy=not args.include_mercy,
        close_score_max=args.close_score_max,
    )
    slim = {k: v for k, v in metrics.items() if k not in ("calibration_bins", "top_coefficients", "feature_names", "hgb")}
    print(json.dumps(slim, indent=2))
    reports = args.reports or default_reports_dir()
    print(f"Metrics: {reports / 'metrics.json'}")
    print(f"Factors: {reports / 'top_factors.md'}")


if __name__ == "__main__":
    main()
