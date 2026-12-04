from __future__ import annotations

import json
from pathlib import Path

from postgame_win_factors.dataset import load_jsonl
from postgame_win_factors.player_profiles import build_player_profiles
from postgame_win_factors.pregame import (
    predict_matchup_from_profiles,
    train_and_save_bundle,
)
from test_features import _export_doc

FIXTURE = Path(__file__).parent / "fixtures" / "minimal_ctf_game.json"


def test_pregame_predict_probability_range(tmp_path):
    base = json.loads(FIXTURE.read_text(encoding="utf-8"))
    docs = [
        _export_doc(base, winner="RED", date="2026-06-01T12:00:00+00:00", red_pts=1400, blue_pts=1300),
        _export_doc(base, winner="BLUE", date="2026-06-02T12:00:00+00:00", red_pts=1200, blue_pts=1450),
        _export_doc(base, winner="RED", date="2026-06-03T12:00:00+00:00", red_pts=1500, blue_pts=1350),
        _export_doc(base, winner="BLUE", date="2026-06-04T12:00:00+00:00", red_pts=1100, blue_pts=1400),
    ]
    data = tmp_path / "games.jsonl"
    data.write_text("\n".join(json.dumps(d) for d in docs), encoding="utf-8")

    bundle = train_and_save_bundle(
        "derived_legacy_kda_dhp",
        data_path=data,
        reports_dir=tmp_path / "reports",
        no_mercy=False,
    )
    loaded_docs = load_jsonl(data, valid_only=True)
    profiles = build_player_profiles(loaded_docs, no_mercy=False)
    red_uuid = "9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6"
    blue_uuid = "7a0f700f-f64b-4d49-9e2c-fa13882a01d6"
    pred = predict_matchup_from_profiles(bundle, [red_uuid], [blue_uuid], profiles)
    assert 0.0 <= pred.p_red_win <= 1.0
    assert len(pred.contributions) == len(bundle.feature_names)
