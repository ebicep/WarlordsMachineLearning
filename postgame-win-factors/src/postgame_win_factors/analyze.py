from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from postgame_win_factors.dataset import default_data_path
from postgame_win_factors.evaluate import default_reports_dir, run_analysis
from postgame_win_factors.feature_sets import ADDON_ANALYSIS_IDS, analyses_addon, analyses_for, default_addon_reports_dir


def compare_summary_row(metrics: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {
        "analysis_id": metrics.get("analysis_id"),
        "feature_count": metrics.get("feature_count"),
        "rows_total": metrics.get("rows_total"),
        "rows_test": metrics.get("rows_test"),
        "in_sample_only": metrics.get("in_sample_only"),
    }
    for key in ("test_accuracy", "test_brier", "test_roc_auc", "train_accuracy", "train_brier"):
        if key in metrics:
            row[key] = metrics[key]
    row["metrics_path"] = metrics.get("metrics_path")
    return row


def run_all_analyses(
    *,
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    train_fraction: float = 0.8,
    no_mercy: bool = True,
    close_score_max: float | None = None,
) -> list[dict[str, Any]]:
    data_path = data_path or default_data_path()
    reports_dir = reports_dir or default_reports_dir()
    analyses = analyses_for(no_mercy=no_mercy, close_score_max=close_score_max)

    results: list[dict[str, Any]] = []
    for aid in analyses:
        if aid == "wide_baseline":
            continue
        fs = analyses[aid]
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
        "no_mercy_filter": no_mercy,
        "close_score_max": close_score_max,
        "analyses": [compare_summary_row(m) for m in results],
    }
    compare_path = reports_dir / "compare.json"
    compare_path.parent.mkdir(parents=True, exist_ok=True)
    compare_path.write_text(json.dumps(compare, indent=2), encoding="utf-8")
    return results


def run_addon_analyses(
    *,
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    train_fraction: float = 0.8,
    no_mercy: bool = True,
    close_score_max: float | None = None,
) -> list[dict[str, Any]]:
    """Train addon bundles only (separate reports tree; core ``compare.json`` unchanged)."""
    data_path = data_path or default_data_path()
    reports_dir = reports_dir or default_addon_reports_dir()
    analyses = analyses_addon(no_mercy=no_mercy, close_score_max=close_score_max)

    results: list[dict[str, Any]] = []
    for aid in ADDON_ANALYSIS_IDS:
        fs = analyses[aid]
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
        "no_mercy_filter": no_mercy,
        "close_score_max": close_score_max,
        "addon": True,
        "excludes_carrier_objective": True,
        "analyses": [compare_summary_row(m) for m in results],
    }
    compare_path = reports_dir / "compare.json"
    compare_path.parent.mkdir(parents=True, exist_ok=True)
    compare_path.write_text(json.dumps(compare, indent=2), encoding="utf-8")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Run post-game win factor ablations")
    parser.add_argument("--data", type=Path, default=None)
    parser.add_argument("--reports", type=Path, default=None)
    parser.add_argument("--train-fraction", type=float, default=0.8)
    parser.add_argument("--analysis", type=str, default=None)
    parser.add_argument("--all", action="store_true")
    parser.add_argument(
        "--addon",
        action="store_true",
        help="Run addon analyses only (DPH/KDA separated + respawn/DHP/KDA/carrier); writes under reports/addon/",
    )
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
        help="Keep only games with |red_points - blue_points| <= POINTS",
    )
    args = parser.parse_args()

    if not args.all and not args.analysis and not args.addon:
        parser.error("Specify --analysis <id>, --all, or --addon")

    no_mercy = not args.include_mercy
    analyses = analyses_for(no_mercy=no_mercy, close_score_max=args.close_score_max)
    addon_analyses = analyses_addon(no_mercy=no_mercy, close_score_max=args.close_score_max)
    all_ids = tuple(k for k in analyses if k != "wide_baseline")

    if args.addon:
        reports_dir = args.reports or default_addon_reports_dir()
        if args.analysis:
            aid = args.analysis
            if aid not in addon_analyses:
                raise SystemExit(
                    f"Unknown addon analysis {aid!r}. Choose from: {', '.join(ADDON_ANALYSIS_IDS)}"
                )
            fs = addon_analyses[aid]
            metrics = run_analysis(
                aid,
                fs.build_frame,
                fs.columns,
                data_path=args.data,
                reports_dir=reports_dir,
                train_fraction=args.train_fraction,
            )
            slim = {k: v for k, v in metrics.items() if k not in ("calibration_bins", "top_coefficients", "feature_names")}
            print(json.dumps(slim, indent=2))
            return
        if args.all:
            results = run_addon_analyses(
                data_path=args.data,
                reports_dir=reports_dir,
                train_fraction=args.train_fraction,
                no_mercy=no_mercy,
                close_score_max=args.close_score_max,
            )
            for m in results:
                slim = {k: v for k, v in m.items() if k not in ("calibration_bins", "top_coefficients", "feature_names")}
                print(json.dumps(slim, indent=2))
            print(f"Addon compare summary: {reports_dir / 'compare.json'}")
            return
        parser.error("With --addon, specify --all or --analysis <addon_id>")

    if args.all:
        results = run_all_analyses(
            data_path=args.data,
            reports_dir=args.reports,
            train_fraction=args.train_fraction,
            no_mercy=no_mercy,
            close_score_max=args.close_score_max,
        )
        for m in results:
            slim = {k: v for k, v in m.items() if k not in ("calibration_bins", "top_coefficients", "feature_names")}
            print(json.dumps(slim, indent=2))
        reports_dir = args.reports or default_reports_dir()
        print(f"Compare summary: {reports_dir / 'compare.json'}")
        return

    aid = args.analysis
    if aid not in analyses:
        raise SystemExit(f"Unknown analysis {aid!r}. Choose from: {', '.join(all_ids)}")

    fs = analyses[aid]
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


if __name__ == "__main__":
    main()
