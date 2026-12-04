from __future__ import annotations

import argparse
import json
from itertools import chain, combinations
from pathlib import Path
from typing import Any

from balance_win_probability.analyze import compare_summary_row
from balance_win_probability.dataset import default_data_path, load_jsonl
from balance_win_probability.evaluate import default_reports_dir, run_logistic_eval, write_metrics
from balance_win_probability.feature_sets import (
    ALL_ANALYSIS_IDS,
    build_family_frames,
    combo_slug,
    merge_families,
)


def all_combination_ids() -> list[tuple[str, ...]]:
    ids = list(ALL_ANALYSIS_IDS)
    return list(
        chain.from_iterable(combinations(ids, r) for r in range(1, len(ids) + 1))
    )


def compare_combination_row(metrics: dict[str, Any], family_ids: tuple[str, ...]) -> dict[str, Any]:
    row = compare_summary_row(metrics)
    row["family_ids"] = list(family_ids)
    row["combination_id"] = metrics.get("analysis_id") or combo_slug(family_ids)
    return row


def run_combination_sweep(
    *,
    data_path: Path | None = None,
    reports_dir: Path | None = None,
    train_fraction: float = 0.8,
    top_k: int = 10,
    write_all_metrics: bool = False,
) -> dict[str, Any]:
    data_path = data_path or default_data_path()
    reports_dir = reports_dir or default_reports_dir()
    combo_reports = reports_dir / "combinations"

    docs = load_jsonl(data_path, valid_only=True)
    if not docs:
        raise RuntimeError(f"No valid rows in {data_path}")

    frames = build_family_frames(docs)
    subset_ids = all_combination_ids()
    results: list[tuple[tuple[str, ...], dict[str, Any]]] = []

    for family_ids in subset_ids:
        frame, cols = merge_families(frames, family_ids)
        if not cols:
            continue
        slug = combo_slug(family_ids)
        metrics = run_logistic_eval(
            frame,
            cols,
            train_fraction=train_fraction,
            data_path=data_path,
            analysis_id=slug,
        )
        results.append((family_ids, metrics))

    def sort_key(item: tuple[tuple[str, ...], dict[str, Any]]) -> tuple[float, float]:
        _, m = item
        brier = m.get("test_brier")
        if brier is None:
            brier = float(m.get("train_brier", 1.0))
        acc = m.get("test_accuracy")
        if acc is None:
            acc = float(m.get("train_accuracy", 0.0))
        return (brier, -acc)

    results.sort(key=sort_key)

    ranked: list[dict[str, Any]] = []
    for family_ids, metrics in results:
        row = compare_combination_row(metrics, family_ids)
        ranked.append(row)

    compare = {
        "data_path": str(data_path),
        "subsets_total": len(subset_ids),
        "subsets_evaluated": len(results),
        "combination_ids": [combo_slug(ids) for ids, _ in results],
        "analyses": ranked,
    }
    compare_path = combo_reports / "compare.json"
    compare_path.parent.mkdir(parents=True, exist_ok=True)
    compare_path.write_text(json.dumps(compare, indent=2), encoding="utf-8")

    write_targets: list[tuple[tuple[str, ...], dict[str, Any]]] = (
        results if write_all_metrics else results[: max(0, top_k)]
    )
    for family_ids, metrics in write_targets:
        slug = combo_slug(family_ids)
        out_path = combo_reports / slug / "metrics.json"
        write_metrics(metrics, out_path)

    return {
        "compare_path": str(compare_path),
        "best_combination_id": ranked[0]["combination_id"] if ranked else None,
        "top_k_metrics_written": len(write_targets),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate all non-empty feature-family combinations (power set)"
    )
    parser.add_argument("--data", type=Path, default=None, help="Path to balances.jsonl")
    parser.add_argument("--reports", type=Path, default=None, help="Base reports directory")
    parser.add_argument("--train-fraction", type=float, default=0.8)
    parser.add_argument(
        "--top-k",
        type=int,
        default=10,
        help="Write full metrics.json for the K best combos by test Brier (default 10)",
    )
    parser.add_argument(
        "--write-all-metrics",
        action="store_true",
        help="Write metrics.json for every subset (127 files)",
    )
    args = parser.parse_args()

    summary = run_combination_sweep(
        data_path=args.data,
        reports_dir=args.reports,
        train_fraction=args.train_fraction,
        top_k=args.top_k,
        write_all_metrics=args.write_all_metrics,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
