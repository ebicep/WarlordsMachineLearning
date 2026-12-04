from __future__ import annotations

import json
from pathlib import Path

from postgame_win_factors.feature_sets import (
    ADDON_ANALYSIS_IDS,
    derived_dph_kda_separated_columns,
    derived_legacy_kda_dhp_columns,
    derived_respawn_dhp_kda_carrier_columns,
    is_excluded_column,
    is_point_related_column,
)
from postgame_win_factors.features import (
    build_feature_matrix,
    game_to_diff_row,
    is_close_score_game,
    is_no_mercy_blowout,
)
from postgame_win_factors.normalize import normalize_game_document

FIXTURE = Path(__file__).parent / "fixtures" / "minimal_ctf_game.json"


def _export_doc(game: dict, *, winner: str = "RED", date: str, red_pts: int, blue_pts: int) -> dict:
    g = json.loads(json.dumps(game))
    g = normalize_game_document(g)
    g["winner"] = winner
    g["exact_date"] = date
    g["red_points"] = red_pts
    g["blue_points"] = blue_pts
    return {"export_valid": True, "export_errors": [], "game": g}


def test_game_to_diff_row_label():
    game = normalize_game_document(json.loads(FIXTURE.read_text(encoding="utf-8")))
    row = game_to_diff_row(game)
    assert row is not None
    assert row["red_won"] == 1
    assert "diff_sum_total_damage" in row
    assert row["diff_sum_total_damage"] > 0
    assert not any(k.startswith("diff_ability_") for k in row)
    assert not any(k.startswith("diff_team_skill_boost_") or k.startswith("diff_team_spec_boost_") for k in row)
    assert "diff_average_respawn_time" in row
    assert "diff_average_dhp" in row
    assert "diff_average_kda" in row
    assert "diff_seconds_in_combat_average" in row


def test_build_feature_matrix_no_nan():
    base = json.loads(FIXTURE.read_text(encoding="utf-8"))
    g2 = normalize_game_document(json.loads(json.dumps(base)))
    g2["players"]["RED"][0].setdefault("ability_stats", {})["EXTRA"] = {"times_used": 10}
    docs = [
        _export_doc(base, winner="RED", date="2026-06-01T12:00:00+00:00", red_pts=1500, blue_pts=1200),
        {"export_valid": True, "game": g2},
    ]
    frame = build_feature_matrix(docs)
    assert frame.select_dtypes(include="number").isna().sum().sum() == 0


def test_build_feature_matrix_smoke():
    base = json.loads(FIXTURE.read_text(encoding="utf-8"))
    docs = [
        _export_doc(base, winner="RED", date="2026-06-01T12:00:00+00:00", red_pts=1500, blue_pts=1200),
        _export_doc(base, winner="BLUE", date="2026-06-02T12:00:00+00:00", red_pts=1100, blue_pts=1400),
        _export_doc(base, winner="RED", date="2026-06-03T12:00:00+00:00", red_pts=1450, blue_pts=1300),
        _export_doc(base, winner="BLUE", date="2026-06-04T12:00:00+00:00", red_pts=1000, blue_pts=1500),
    ]
    frame = build_feature_matrix(docs)
    assert len(frame) == 4
    assert "red_won" in frame.columns
    assert frame["red_won"].nunique() == 2


def test_no_mercy_excludes_blowouts():
    base = json.loads(FIXTURE.read_text(encoding="utf-8"))
    docs = [
        _export_doc(base, winner="RED", date="2026-06-01T12:00:00+00:00", red_pts=1500, blue_pts=1200),
        _export_doc(base, winner="BLUE", date="2026-06-02T12:00:00+00:00", red_pts=1100, blue_pts=1400),
    ]
    blowout = _export_doc(base, winner="RED", date="2026-06-03T12:00:00+00:00", red_pts=2000, blue_pts=500)
    assert is_no_mercy_blowout(blowout["game"])
    all_docs = docs + [blowout]
    assert len(build_feature_matrix(all_docs, no_mercy=False)) == 3
    assert len(build_feature_matrix(all_docs, no_mercy=True)) == 2


def test_excluded_columns_dropped_from_wide_and_legacy_kda_dhp():
    base = json.loads(FIXTURE.read_text(encoding="utf-8"))
    docs = [
        _export_doc(base, winner="RED", date="2026-06-01T12:00:00+00:00", red_pts=1500, blue_pts=1200),
        _export_doc(base, winner="BLUE", date="2026-06-02T12:00:00+00:00", red_pts=1100, blue_pts=1400),
    ]
    frame = build_feature_matrix(docs)
    legacy = derived_legacy_kda_dhp_columns(frame)
    assert "diff_flag_captures_average" not in legacy
    assert all(not is_excluded_column(c) for c in legacy)
    from postgame_win_factors.evaluate import feature_columns

    wide = feature_columns(frame)
    assert not any(is_excluded_column(c) for c in wide)
    assert not any(is_point_related_column(c) for c in wide)
    assert not any("flag_capture" in c or "flag_return" in c for c in wide)


def test_addon_feature_column_sets():
    base = json.loads(FIXTURE.read_text(encoding="utf-8"))
    docs = [
        _export_doc(base, winner="RED", date="2026-06-01T12:00:00+00:00", red_pts=1500, blue_pts=1200),
        _export_doc(base, winner="BLUE", date="2026-06-02T12:00:00+00:00", red_pts=1100, blue_pts=1400),
    ]
    frame = build_feature_matrix(docs)
    separated = derived_dph_kda_separated_columns(frame)
    assert "diff_average_dhp" not in separated
    assert "diff_team_kda" not in separated
    assert len(separated) == 10
    carrier = derived_respawn_dhp_kda_carrier_columns(frame)
    assert carrier == [
        "diff_average_respawn_time",
        "diff_average_dhp",
        "diff_average_kda",
        "diff_total_damage_on_carrier_average",
        "diff_total_healing_on_carrier_average",
        "diff_seconds_in_combat_average",
    ]
    assert set(ADDON_ANALYSIS_IDS) == {"derived_dph_kda_separated", "derived_respawn_dhp_kda_carrier"}


def test_close_score_max_filter():
    base = json.loads(FIXTURE.read_text(encoding="utf-8"))
    close = _export_doc(base, winner="RED", date="2026-06-01T12:00:00+00:00", red_pts=1400, blue_pts=1300)
    wide = _export_doc(base, winner="BLUE", date="2026-06-02T12:00:00+00:00", red_pts=900, blue_pts=1400)
    assert is_close_score_game(close["game"], max_margin=250)
    assert not is_close_score_game(wide["game"], max_margin=250)
    docs = [close, wide]
    assert len(build_feature_matrix(docs, no_mercy=False, close_score_max=250)) == 1
