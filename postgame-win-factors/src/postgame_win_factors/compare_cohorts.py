from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from postgame_win_factors.analyze import compare_summary_row, run_addon_analyses, run_all_analyses
from postgame_win_factors.feature_sets import default_addon_reports_dir
from postgame_win_factors.dataset import default_data_path, load_jsonl
from postgame_win_factors.evaluate import (
    default_reports_dir,
    feature_columns,
    run_hgb_eval,
    run_logistic_eval,
)
from postgame_win_factors.features import (
    DEFAULT_CLOSE_SCORE_MAX,
    NO_MERCY_MARGIN_THRESHOLD,
    build_feature_matrix,
)
from postgame_win_factors.train import run_train


@dataclass(frozen=True)
class Cohort:
    cohort_id: str
    label: str
    no_mercy: bool
    close_score_max: float | None


COHORTS: tuple[Cohort, ...] = (
    Cohort(
        "all_games",
        f"All counted games (n=814)",
        no_mercy=False,
        close_score_max=None,
    ),
    Cohort(
        "competitive_no_mercy",
        f"|margin| <= {int(NO_MERCY_MARGIN_THRESHOLD)} (exclude blowouts)",
        no_mercy=True,
        close_score_max=None,
    ),
    Cohort(
        "close_score",
        f"|margin| <= {int(DEFAULT_CLOSE_SCORE_MAX)} (close on scoreboard)",
        no_mercy=False,
        close_score_max=DEFAULT_CLOSE_SCORE_MAX,
    ),
)


def _wide_summary(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "rows_total": metrics.get("rows_total"),
        "rows_test": metrics.get("rows_test"),
        "feature_count": metrics.get("feature_count"),
        "test_accuracy": metrics.get("test_accuracy"),
        "test_brier": metrics.get("test_brier"),
        "test_roc_auc": metrics.get("test_roc_auc"),
        "top_coefficients": metrics.get("top_coefficients", [])[:10],
    }


def run_cohort_compare(
    *,
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    train_fraction: float = 0.8,
    write_per_cohort_reports: bool = True,
) -> dict[str, Any]:
    data_path = data_path or default_data_path()
    reports_dir = reports_dir or default_reports_dir()
    docs = load_jsonl(data_path, valid_only=True)

    out: dict[str, Any] = {
        "data_path": str(data_path),
        "train_fraction": train_fraction,
        "cohorts": [],
    }

    for cohort in COHORTS:
        cohort_reports = reports_dir / "cohorts" / cohort.cohort_id if write_per_cohort_reports else None

        frame = build_feature_matrix(
            docs,
            no_mercy=cohort.no_mercy,
            close_score_max=cohort.close_score_max,
        )
        if frame.empty:
            raise RuntimeError(f"Cohort {cohort.cohort_id} has no rows")

        cols = feature_columns(frame)
        logistic = run_logistic_eval(
            frame,
            cols,
            train_fraction=train_fraction,
            data_path=data_path,
            analysis_id="wide_baseline",
        )
        hgb = run_hgb_eval(frame, cols, train_fraction=train_fraction)
        wide = {
            **_wide_summary(logistic),
            "no_mercy_filter": cohort.no_mercy,
            "close_score_max": cohort.close_score_max,
            "hgb_test_roc_auc": hgb.get("test_roc_auc"),
        }

        ablations: list[dict[str, Any]] = []
        if cohort_reports is not None:
            run_train(
                data_path=data_path,
                reports_dir=cohort_reports,
                train_fraction=train_fraction,
                no_mercy=cohort.no_mercy,
                close_score_max=cohort.close_score_max,
            )
            ablation_metrics = run_all_analyses(
                data_path=data_path,
                reports_dir=cohort_reports,
                train_fraction=train_fraction,
                no_mercy=cohort.no_mercy,
                close_score_max=cohort.close_score_max,
            )
            ablations = [compare_summary_row(m) for m in ablation_metrics]

        out["cohorts"].append(
            {
                "cohort_id": cohort.cohort_id,
                "label": cohort.label,
                "no_mercy_filter": cohort.no_mercy,
                "close_score_max": cohort.close_score_max,
                "wide_baseline": wide,
                "ablations": ablations,
                "reports_dir": str(cohort_reports) if cohort_reports else None,
            }
        )

    summary_path = reports_dir / "cohort_compare.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    out["summary_path"] = str(summary_path)
    return out


def run_addon_cohort_compare(
    *,
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    train_fraction: float = 0.8,
) -> dict[str, Any]:
    """Addon ablations per cohort under ``reports/addon/cohorts/`` (core cohort_compare untouched)."""
    data_path = data_path or default_data_path()
    base_reports = reports_dir or default_addon_reports_dir()

    out: dict[str, Any] = {
        "data_path": str(data_path),
        "train_fraction": train_fraction,
        "addon": True,
        "excludes_carrier_objective": True,
        "cohorts": [],
    }

    for cohort in COHORTS:
        cohort_reports = base_reports / "cohorts" / cohort.cohort_id
        ablation_metrics = run_addon_analyses(
            data_path=data_path,
            reports_dir=cohort_reports,
            train_fraction=train_fraction,
            no_mercy=cohort.no_mercy,
            close_score_max=cohort.close_score_max,
        )
        frame = build_feature_matrix(
            load_jsonl(data_path, valid_only=True),
            no_mercy=cohort.no_mercy,
            close_score_max=cohort.close_score_max,
        )
        out["cohorts"].append(
            {
                "cohort_id": cohort.cohort_id,
                "label": cohort.label,
                "no_mercy_filter": cohort.no_mercy,
                "close_score_max": cohort.close_score_max,
                "rows_total": len(frame),
                "ablations": [compare_summary_row(m) for m in ablation_metrics],
                "reports_dir": str(cohort_reports),
            }
        )

    summary_path = base_reports / "cohort_compare.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    out["summary_path"] = str(summary_path)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare win-factor models across game score cohorts")
    parser.add_argument("--data", type=Path, default=None)
    parser.add_argument("--reports", type=Path, default=None)
    parser.add_argument("--train-fraction", type=float, default=0.8)
    parser.add_argument("--no-per-cohort-reports", action="store_true")
    parser.add_argument(
        "--addon",
        action="store_true",
        help="Compare addon feature sets only; writes reports/addon/cohort_compare.json",
    )
    args = parser.parse_args()

    if args.addon:
        result = run_addon_cohort_compare(
            data_path=args.data,
            reports_dir=args.reports,
            train_fraction=args.train_fraction,
        )
        print(json.dumps({"summary_path": result["summary_path"], "cohorts": result["cohorts"]}, indent=2))
        print(f"Addon cohort comparison: {result['summary_path']}")
        return

    result = run_cohort_compare(
        data_path=args.data,
        reports_dir=args.reports,
        train_fraction=args.train_fraction,
        write_per_cohort_reports=not args.no_per_cohort_reports,
    )
    slim = {
        "summary_path": result["summary_path"],
        "cohorts": [
            {
                "cohort_id": c["cohort_id"],
                "label": c["label"],
                "rows_total": c["wide_baseline"]["rows_total"],
                "wide_test_roc_auc": c["wide_baseline"]["test_roc_auc"],
            }
            for c in result["cohorts"]
        ],
    }
    print(json.dumps(slim, indent=2))
    print(f"Full comparison: {result['summary_path']}")


if __name__ == "__main__":
    main()
