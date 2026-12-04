from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from balance_win_probability.dataset import default_data_path
from balance_win_probability.evaluate import default_reports_dir, run_analysis
from balance_win_probability.feature_sets import ALL_ANALYSIS_IDS, ANALYSES


def compare_summary_row(metrics: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {
        "analysis_id": metrics.get("analysis_id"),
        "feature_count": metrics.get("feature_count"),
        "rows_total": metrics.get("rows_total"),
        "rows_test": metrics.get("rows_test"),
        "in_sample_only": metrics.get("in_sample_only"),
    }
    for key in ("test_accuracy", "test_brier", "test_log_loss"):
        if key in metrics:
            row[key] = metrics[key]
    if "test_accuracy" not in row and "train_accuracy" in metrics:
        row["train_accuracy"] = metrics["train_accuracy"]
        row["train_brier"] = metrics.get("train_brier")
    row["metrics_path"] = metrics.get("metrics_path")
    return row


def run_all_analyses(
    *,
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    train_fraction: float = 0.8,
    analysis_ids: tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
    data_path = data_path or default_data_path()
    reports_dir = reports_dir or default_reports_dir()
    ids = analysis_ids or ALL_ANALYSIS_IDS

    results: list[dict[str, Any]] = []
    for aid in ids:
        fs = ANALYSES[aid]
        metrics = run_analysis(
            aid,
            fs.build_frame,
            fs.columns,
            data_path=data_path,
            reports_dir=reports_dir,
            train_fraction=train_fraction,
        )
        results.append(metrics)

    compare = {
        "data_path": str(data_path),
        "analyses": [compare_summary_row(m) for m in results],
    }
    compare_path = reports_dir / "compare.json"
    compare_path.parent.mkdir(parents=True, exist_ok=True)
    compare_path.write_text(json.dumps(compare, indent=2), encoding="utf-8")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Run independent win-probability feature analyses")
    parser.add_argument("--data", type=Path, default=None, help="Path to balances.jsonl")
    parser.add_argument("--reports", type=Path, default=None, help="Directory for per-analysis metrics")
    parser.add_argument("--train-fraction", type=float, default=0.8)
    parser.add_argument("--analysis", type=str, default=None, help="Single analysis id")
    parser.add_argument("--all", action="store_true", help="Run all v1 analyses and write compare.json")
    args = parser.parse_args()

    if not args.all and not args.analysis:
        parser.error("Specify --analysis <id> or --all")

    if args.all:
        results = run_all_analyses(
            data_path=args.data,
            reports_dir=args.reports,
            train_fraction=args.train_fraction,
        )
        for m in results:
            slim = {k: v for k, v in m.items() if k not in ("calibration_bins", "top_coefficients", "feature_names")}
            print(json.dumps(slim, indent=2))
        reports_dir = args.reports or default_reports_dir()
        print(f"Compare summary: {reports_dir / 'compare.json'}")
        return

    aid = args.analysis
    if aid not in ANALYSES:
        raise SystemExit(f"Unknown analysis {aid!r}. Choose from: {', '.join(ALL_ANALYSIS_IDS)}")

    fs = ANALYSES[aid]
    metrics = run_analysis(
        aid,
        fs.build_frame,
        fs.columns,
        data_path=args.data,
        reports_dir=args.reports,
        train_fraction=args.train_fraction,
    )
    slim = {k: v for k, v in metrics.items() if k not in ("calibration_bins", "top_coefficients", "feature_names")}
    print(json.dumps(slim, indent=2))
    print(f"Full metrics: {metrics['metrics_path']}")


if __name__ == "__main__":
    main()
