from __future__ import annotations

import json
from pathlib import Path

from postgame_win_factors.evaluate_balance_holdout import run_balance_holdout
from postgame_win_factors.pregame import train_and_save_bundle
from test_features import _export_doc

FIXTURE = Path(__file__).parent / "fixtures" / "minimal_ctf_game.json"

RED = "9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6"
BLUE = "7a0f700f-f64b-4d49-9e2c-fa13882a01d6"


def _balance_export_row(*, created_at: str, red_won: bool, balance_id: str) -> dict:
    winners_uuid = RED if red_won else BLUE
    losers_uuid = BLUE if red_won else RED
    return {
        "balance_id": balance_id,
        "game_id": "000000000000000000000001",
        "created_at": created_at,
        "total_off": 0,
        "balance": [
            {"specs": [{"uuid": BLUE, "off": False}]},
            {"specs": [{"uuid": RED, "off": False}]},
        ],
        "meta": {"time": created_at},
        "input": {
            "winners": [{"uuid": winners_uuid, "name": "w", "kills": 1, "deaths": 0}],
            "losers": [{"uuid": losers_uuid, "name": "l", "kills": 0, "deaths": 1}],
            "game_id": "000000000000000000000001",
        },
        "label": {"team0_won": not red_won},
        "export_valid": True,
        "export_errors": [],
    }


def test_holdout_smoke(tmp_path):
    base = json.loads(FIXTURE.read_text(encoding="utf-8"))
    docs = [
        _export_doc(base, winner="RED", date="2026-06-01T12:00:00+00:00", red_pts=1400, blue_pts=1300),
        _export_doc(base, winner="BLUE", date="2026-06-02T12:00:00+00:00", red_pts=1200, blue_pts=1450),
        _export_doc(base, winner="RED", date="2026-06-03T12:00:00+00:00", red_pts=1500, blue_pts=1350),
        _export_doc(base, winner="BLUE", date="2026-06-04T12:00:00+00:00", red_pts=1100, blue_pts=1400),
    ]
    data = tmp_path / "games.jsonl"
    data.write_text("\n".join(json.dumps(d) for d in docs), encoding="utf-8")
    reports = tmp_path / "reports"
    train_and_save_bundle(
        "derived_legacy_kda_dhp",
        data_path=data,
        reports_dir=reports,
        no_mercy=False,
    )

    balances = tmp_path / "holdout.jsonl"
    rows = [
        _balance_export_row(
            created_at="2026-06-05T18:00:00+00:00",
            red_won=True,
            balance_id="11111111-1111-1111-1111-111111111111",
        ),
        _balance_export_row(
            created_at="2026-06-05T19:00:00+00:00",
            red_won=False,
            balance_id="22222222-2222-2222-2222-222222222222",
        ),
    ]
    balances.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")

    out_dir = tmp_path / "holdout_reports"
    metrics = run_balance_holdout(
        balances,
        analysis_ids=["derived_legacy_kda_dhp"],
        reports_out=out_dir,
        data_path=data,
        reports_dir=reports,
        no_mercy=False,
    )

    assert metrics["n_games"] == 2
    assert "accuracy" in metrics
    assert "brier" in metrics
    assert (out_dir / "predictions.jsonl").is_file()
    assert (out_dir / "summary.md").is_file()

    lines = (out_dir / "predictions.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    for line in lines:
        row = json.loads(line)
        pred_red = row["p_red_win"] >= 0.5
        assert row["correct"] == (pred_red == row["red_won"])
