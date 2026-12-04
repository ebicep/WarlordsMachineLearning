import json
from pathlib import Path

from balance_win_probability.combinations import all_combination_ids, run_combination_sweep
from balance_win_probability.dataset import load_jsonl
from balance_win_probability.feature_sets import (
    ANALYSES,
    build_family_frames,
    merge_families,
)
from balance_win_probability.evaluate import run_logistic_eval

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "smoke_balances.jsonl"


def test_all_combination_ids_is_power_set():
    combos = all_combination_ids()
    assert len(combos) == 127
    assert ("weight_only",) in combos
    assert tuple(sorted(ANALYSES.keys())) in [tuple(sorted(c)) for c in combos]


def test_merge_families_dedupes_weight_and_form():
    docs = load_jsonl(FIXTURE, valid_only=True)
    frames = build_family_frames(docs)
    _, cols = merge_families(frames, ("weight_only", "form_totals"))
    assert len(cols) == 6
    assert cols == list(ANALYSES["form_totals"].column_names or [])


def test_combination_eval_smoke(tmp_path: Path):
    docs = load_jsonl(FIXTURE, valid_only=True)
    frames = build_family_frames(docs)
    frame, cols = merge_families(frames, ("weight_only", "requested_specs"))
    metrics = run_logistic_eval(frame, cols, train_fraction=0.8, analysis_id="smoke_combo")
    assert metrics["feature_count"] > 0


def test_run_combination_sweep_writes_compare(tmp_path: Path):
    summary = run_combination_sweep(
        data_path=FIXTURE,
        reports_dir=tmp_path,
        top_k=3,
    )
    compare_path = Path(summary["compare_path"])
    assert compare_path.exists()
    payload = json.loads(compare_path.read_text(encoding="utf-8"))
    assert payload["subsets_evaluated"] == 127
    assert summary["top_k_metrics_written"] == 3
