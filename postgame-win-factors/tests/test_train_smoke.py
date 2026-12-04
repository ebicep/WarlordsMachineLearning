from __future__ import annotations

import json
from pathlib import Path

from postgame_win_factors.features import build_feature_matrix
from postgame_win_factors.normalize import normalize_game_document
from postgame_win_factors.train import run_train

FIXTURE = Path(__file__).parent / "fixtures" / "minimal_ctf_game.json"


def _make_smoke_jsonl(path: Path) -> None:
    base = json.loads(FIXTURE.read_text(encoding="utf-8"))
    lines = []
    for i, (winner, red, blue) in enumerate(
        [
            ("RED", 1500, 1200),
            ("BLUE", 1100, 1400),
            ("RED", 1450, 1300),
            ("BLUE", 1000, 1500),
            ("RED", 1480, 1250),
            ("BLUE", 1050, 1450),
        ]
    ):
        g = normalize_game_document(json.loads(json.dumps(base)))
        g["winner"] = winner
        g["exact_date"] = f"2026-06-{i + 1:02d}T12:00:00+00:00"
        g["red_points"] = red
        g["blue_points"] = blue
        lines.append(
            json.dumps(
                {
                    "export_valid": True,
                    "export_errors": [],
                    "game_id": f"id-{i}",
                    "exact_date": g["exact_date"],
                    "game": g,
                }
            )
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_run_train_smoke(tmp_path: Path):
    data = tmp_path / "games.jsonl"
    reports = tmp_path / "reports"
    _make_smoke_jsonl(data)
    metrics = run_train(data_path=data, reports_dir=reports, train_fraction=0.67)
    assert metrics["rows_total"] == 6
    assert (reports / "metrics.json").is_file()
    assert (reports / "top_factors.md").is_file()
    assert "top_coefficients" in metrics
