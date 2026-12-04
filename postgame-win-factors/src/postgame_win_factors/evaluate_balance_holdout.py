"""Batch holdout evaluation: predict_matchup on exported experimental balances."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss

from postgame_win_factors.balance_labels import red_won_from_export_row
from postgame_win_factors.dataset import default_data_path
from postgame_win_factors.predict_matchup import default_prediction_analysis_ids
from postgame_win_factors.pregame import (
    default_reports_dir,
    reports_dir_for_analysis,
    run_local_balance_prediction,
    run_local_balance_predictions,
)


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


def load_balances_jsonl(path: Path, *, valid_only: bool = True) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Missing balances file: {path}")
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8-sig") as handle:
        for line_no, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                doc = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {line_no} of {path}") from exc
            if valid_only and not doc.get("export_valid"):
                continue
            rows.append(doc)
    rows.sort(key=lambda d: str(d.get("created_at") or ""))
    return rows


def export_row_to_balance_doc(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "balance_id": row.get("balance_id"),
        "game_id": row.get("game_id"),
        "created_at": row.get("created_at"),
        "balance": row.get("balance"),
        "meta": row.get("meta") or {},
    }


@dataclass
class HoldoutRowResult:
    balance_id: str
    game_id: str | None
    created_at: str
    analysis_id: str
    p_red_win: float
    p_blue_win: float
    red_won: bool
    correct: bool
    confidence: float
    profile_cutoff: str | None
    contributions: list[dict[str, Any]]

    def to_json(self) -> dict[str, Any]:
        return {
            "balance_id": self.balance_id,
            "game_id": self.game_id,
            "created_at": self.created_at,
            "analysis_id": self.analysis_id,
            "p_red_win": self.p_red_win,
            "p_blue_win": self.p_blue_win,
            "red_won": self.red_won,
            "correct": self.correct,
            "confidence": round(self.confidence, 4),
            "profile_cutoff": self.profile_cutoff,
            "contributions": self.contributions,
        }


def _prediction_block(out: dict[str, Any], analysis_id: str) -> dict[str, Any]:
    if "p_red_win" in out:
        return out
    predictions = out.get("predictions") or {}
    block = predictions.get(analysis_id)
    if block is None:
        raise KeyError(f"Missing prediction for analysis_id={analysis_id}")
    return block


def score_single_row(
    row: dict[str, Any],
    *,
    analysis_id: str,
    data_path: Path,
    reports_dir: Path | None,
    no_mercy: bool,
    include_off: bool,
) -> HoldoutRowResult | None:
    red_won = red_won_from_export_row(row)
    if red_won is None:
        return None

    balance_doc = export_row_to_balance_doc(row)
    out = run_local_balance_prediction(
        balance_doc,
        analysis_id=analysis_id,
        data_path=data_path,
        reports_dir=reports_dir,
        no_mercy=no_mercy,
        include_off=include_off,
        use_profile_cache=True,
    )
    block = _prediction_block(out, analysis_id)
    p_red = float(block["p_red_win"])
    pred_red = p_red >= 0.5
    confidence = max(p_red, 1.0 - p_red)
    return HoldoutRowResult(
        balance_id=str(row.get("balance_id") or ""),
        game_id=str(row["game_id"]) if row.get("game_id") else None,
        created_at=str(row.get("created_at") or ""),
        analysis_id=analysis_id,
        p_red_win=p_red,
        p_blue_win=float(block.get("p_blue_win", 1.0 - p_red)),
        red_won=red_won,
        correct=pred_red == red_won,
        confidence=confidence,
        profile_cutoff=out.get("profile_cutoff"),
        contributions=block.get("contributions") or [],
    )


def aggregate_metrics(
    results: list[HoldoutRowResult],
    *,
    analysis_id: str,
    balances_path: Path,
) -> dict[str, Any]:
    y_true = np.array([1 if r.red_won else 0 for r in results], dtype=int)
    y_prob = np.array([r.p_red_win for r in results], dtype=float)
    pred = (y_prob >= 0.5).astype(int)

    metrics: dict[str, Any] = {
        "analysis_id": analysis_id,
        "balances_path": str(balances_path.resolve()),
        "n_games": len(results),
        "n_skipped": 0,
    }
    if len(results) < 1:
        metrics["note"] = "No scorable games."
        return metrics

    metrics["accuracy"] = float(accuracy_score(y_true, pred))
    metrics["brier"] = float(brier_score_loss(y_true, y_prob))
    if len(np.unique(y_true)) >= 2:
        metrics["log_loss"] = float(log_loss(y_true, y_prob))
    metrics["calibration_bins"] = calibration_bins(y_true, y_prob)
    metrics["mean_confidence"] = float(np.mean([r.confidence for r in results]))
    metrics["mean_confidence_wrong"] = float(
        np.mean([r.confidence for r in results if not r.correct])
    ) if any(not r.correct for r in results) else None
    return metrics


def _load_historical_test_brier(analysis_id: str, reports_dir: Path | None) -> float | None:
    candidates = [
        reports_dir_for_analysis(analysis_id, reports_dir) / analysis_id / "metrics.json",
        (reports_dir or default_reports_dir()) / analysis_id / "metrics.json",
        (reports_dir or default_reports_dir()) / "metrics.json",
    ]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if doc.get("analysis_id") not in (None, analysis_id):
            continue
        value = doc.get("test_brier")
        if value is not None:
            return float(value)
    return None


def write_summary_md(
    path: Path,
    *,
    metrics: dict[str, Any],
    results: list[HoldoutRowResult],
    min_confidence: float,
    historical_test_brier: float | None,
) -> None:
    lines: list[str] = [
        "# Balance holdout summary",
        "",
        f"- Analysis: `{metrics.get('analysis_id')}`",
        f"- Games scored: {metrics.get('n_games')}",
    ]
    if "accuracy" in metrics:
        lines.append(f"- Accuracy: {metrics['accuracy']:.3f}")
        lines.append(f"- Brier: {metrics['brier']:.4f}")
        if metrics.get("log_loss") is not None:
            lines.append(f"- Log loss: {metrics['log_loss']:.4f}")
    if historical_test_brier is not None and "brier" in metrics:
        delta = metrics["brier"] - historical_test_brier
        lines.append(f"- Offline test Brier (reference): {historical_test_brier:.4f} (holdout − ref = {delta:+.4f})")
    lines.append("")

    flagged = [
        r for r in results
        if not r.correct and r.confidence >= min_confidence
    ]
    flagged.sort(key=lambda r: r.confidence, reverse=True)
    lines.append(f"## High-confidence wrong (confidence ≥ {min_confidence})")
    lines.append("")
    if not flagged:
        lines.append("_None._")
    else:
        for r in flagged:
            lines.append(
                f"- `{r.balance_id}` @ {r.created_at}: "
                f"P(RED)={r.p_red_win:.3f}, actual RED won={r.red_won}"
            )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def run_balance_holdout(
    balances_path: Path,
    *,
    analysis_ids: list[str],
    reports_out: Path,
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    no_mercy: bool = True,
    include_off: bool = False,
    min_confidence: float = 0.65,
) -> dict[str, Any]:
    data_path = data_path or default_data_path()
    rows = load_balances_jsonl(balances_path, valid_only=True)
    reports_out.mkdir(parents=True, exist_ok=True)

    primary = analysis_ids[0]
    results: list[HoldoutRowResult] = []
    skipped = 0
    for row in rows:
        if len(analysis_ids) == 1:
            scored = score_single_row(
                row,
                analysis_id=primary,
                data_path=data_path,
                reports_dir=reports_dir,
                no_mercy=no_mercy,
                include_off=include_off,
            )
            if scored is None:
                skipped += 1
                continue
            results.append(scored)
        else:
            balance_doc = export_row_to_balance_doc(row)
            red_won = red_won_from_export_row(row)
            if red_won is None:
                skipped += 1
                continue
            multi = run_local_balance_predictions(
                balance_doc,
                analysis_ids,
                data_path=data_path,
                reports_dir=reports_dir,
                no_mercy=no_mercy,
                include_off=include_off,
            )
            block = _prediction_block(multi, primary)
            p_red = float(block["p_red_win"])
            pred_red = p_red >= 0.5
            results.append(
                HoldoutRowResult(
                    balance_id=str(row.get("balance_id") or ""),
                    game_id=str(row["game_id"]) if row.get("game_id") else None,
                    created_at=str(row.get("created_at") or ""),
                    analysis_id=primary,
                    p_red_win=p_red,
                    p_blue_win=float(block.get("p_blue_win", 1.0 - p_red)),
                    red_won=red_won,
                    correct=pred_red == red_won,
                    confidence=max(p_red, 1.0 - p_red),
                    profile_cutoff=multi.get("profile_cutoff"),
                    contributions=block.get("contributions") or [],
                )
            )

    predictions_path = reports_out / "predictions.jsonl"
    with predictions_path.open("w", encoding="utf-8") as handle:
        for item in results:
            handle.write(json.dumps(item.to_json()) + "\n")

    metrics = aggregate_metrics(results, analysis_id=primary, balances_path=balances_path)
    metrics["n_skipped"] = skipped
    metrics["predictions_jsonl"] = str(predictions_path.resolve())
    metrics_path = reports_out / "metrics.json"
    metrics_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    metrics["metrics_path"] = str(metrics_path.resolve())

    hist_brier = _load_historical_test_brier(primary, reports_dir)
    summary_path = reports_out / "summary.md"
    write_summary_md(
        summary_path,
        metrics=metrics,
        results=results,
        min_confidence=min_confidence,
        historical_test_brier=hist_brier,
    )
    metrics["summary_path"] = str(summary_path.resolve())
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Score exported experimental balances with predict_matchup (holdout labels).",
    )
    parser.add_argument(
        "--balances",
        type=Path,
        required=True,
        help="Path to balances.jsonl from balance-win-probability export",
    )
    parser.add_argument(
        "--reports",
        type=Path,
        default=None,
        help="Output directory (default: reports/holdout/<utc-date> inferred from first row)",
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=None,
        help="games.jsonl for player profiles (default: data/games.jsonl)",
    )
    parser.add_argument(
        "--analysis",
        action="append",
        dest="analyses",
        metavar="ID",
        help="Feature analysis_id (repeatable). Default: derived_legacy_kda_dhp",
    )
    parser.add_argument(
        "--all-analyses",
        action="store_true",
        help="Score using all core analysis_ids (metrics on the first / default analysis)",
    )
    parser.add_argument(
        "--include-addon",
        action="store_true",
        help="With --all-analyses, also include addon models",
    )
    parser.add_argument("--include-mercy", action="store_true", help="Include no-mercy blowouts in profile scan")
    parser.add_argument("--include-off", action="store_true", help="Include off-spec players in rosters")
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=0.65,
        help="Threshold for high-confidence wrong list in summary.md",
    )
    args = parser.parse_args()

    if args.all_analyses:
        analysis_ids = default_prediction_analysis_ids(include_addon=args.include_addon)
    elif args.analyses:
        analysis_ids = args.analyses
    else:
        analysis_ids = ["derived_legacy_kda_dhp"]

    reports_out = args.reports
    if reports_out is None:
        rows = load_balances_jsonl(args.balances, valid_only=False)
        day = "unknown"
        for row in rows:
            created = str(row.get("created_at") or "")
            if len(created) >= 10:
                day = created[:10]
                break
        reports_out = default_reports_dir() / "holdout" / day

    metrics = run_balance_holdout(
        args.balances,
        analysis_ids=analysis_ids,
        reports_out=reports_out,
        data_path=args.data,
        no_mercy=not args.include_mercy,
        include_off=args.include_off,
        min_confidence=args.min_confidence,
    )
    printable = {k: v for k, v in metrics.items() if k != "calibration_bins"}
    print(json.dumps(printable, indent=2))
    print(f"Full metrics: {metrics['metrics_path']}")
    print(f"Predictions: {metrics['predictions_jsonl']}")
    print(f"Summary: {metrics['summary_path']}")


if __name__ == "__main__":
    main()
