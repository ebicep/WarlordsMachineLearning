from __future__ import annotations

import json
from pathlib import Path

from postgame_win_factors.balance_input import parse_posted_balance
from postgame_win_factors.pregame import run_local_balance_prediction

BALANCE_SAMPLE = {
    "balance_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
    "created_at": "2026-12-01T12:00:00+00:00",
    "balance": [
        {
            "specs": [
                {"uuid": "11111111-1111-1111-1111-111111111102", "off": False},
                {"uuid": "11111111-1111-1111-1111-111111111103", "off": False},
            ]
        },
        {
            "specs": [
                {"uuid": "9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6", "off": False},
            ]
        },
    ],
    "meta": {"time": "2026-12-01T12:00:00Z"},
}


def test_parse_bare_balance_array():
    teams = BALANCE_SAMPLE["balance"]
    red, blue, before, meta = parse_posted_balance(teams)
    assert meta["balance_id"] is None
    assert meta["team_mapping"]["balance_0"] == "BLUE"
    assert before is None
    assert len(red) == 1
    assert len(blue) == 2


def test_parse_balance_only_object():
    doc = {"balance": BALANCE_SAMPLE["balance"]}
    red, blue, before, meta = parse_posted_balance(doc)
    assert meta["balance_id"] is None
    assert red[0] == "9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6"


def test_parse_posted_balance_team_order():
    red, blue, before, meta = parse_posted_balance(BALANCE_SAMPLE)
    assert meta["team_mapping"]["balance_0"] == "BLUE"
    assert meta["team_mapping"]["balance_1"] == "RED"
    assert blue[0].startswith("11111111")
    assert red[0] == "9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6"
    assert before is not None


def test_run_local_balance_unknown_player_gets_dataset_average(tmp_path):
    reports = tmp_path / "reports"
    data = Path(__file__).resolve().parents[1] / "data" / "games.jsonl"
    if not data.is_file():
        return
    out = run_local_balance_prediction(
        BALANCE_SAMPLE,
        data_path=data,
        reports_dir=reports,
        no_mercy=True,
    )
    unknown = [p for p in out["players"]["BLUE"] if p["uuid"].startswith("11111111")]
    assert unknown
    assert unknown[0]["profile_source"] == "dataset_average"
    assert 0.0 <= out["p_red_win"] <= 1.0
