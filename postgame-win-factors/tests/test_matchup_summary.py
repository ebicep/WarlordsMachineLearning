from __future__ import annotations

from postgame_win_factors.matchup_summary import format_matchup_summary


def test_format_matchup_summary_multi_model():
    out = {
        "balance": {"blue_count": 9, "red_count": 9, "balance_id": None},
        "players": {
            "RED": [{"uuid": "a", "games_in_dataset": 0, "profile_source": "dataset_average"}],
            "BLUE": [{"uuid": "b", "games_in_dataset": 5, "profile_source": "player"}],
        },
        "predictions": {
            "combat_totals": {
                "p_red_win": 0.48,
                "p_blue_win": 0.52,
                "features": {"diff_team_kda": 0.0},
                "contributions": [
                    {"feature": "diff_team_kda", "logit_contribution": -0.02},
                ],
            },
        },
        "note": "test note",
    }
    text = format_matchup_summary(out)
    assert "MATCHUP SUMMARY" in text
    assert "Combat totals" in text
    assert "48.0%" in text
    assert "test note" in text
