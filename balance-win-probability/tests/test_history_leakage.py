from __future__ import annotations

from balance_win_probability.history import RollingHistory, laplace_win_rate


def _mini_doc(
    created_at: str,
    team0_uuids: list[str],
    team1_uuids: list[str],
    team0_specs: list[str],
    team1_specs: list[str],
    team0_won: bool,
) -> dict:
    def specs(uuids: list[str], names: list[str]) -> list[dict]:
        return [
            {"uuid": uid, "spec": sp, "weight": 50, "win_loss": 0, "net_kd_per_game": 0.0}
            for uid, sp in zip(uuids, names)
        ]

    return {
        "balance_id": created_at,
        "created_at": created_at,
        "balance": [
            {"total_weight": 100, "specs": specs(team0_uuids, team0_specs)},
            {"total_weight": 100, "specs": specs(team1_uuids, team1_specs)},
        ],
        "label": {"team0_won": team0_won},
    }


def test_first_game_h2h_has_no_prior_support():
    history = RollingHistory()
    doc = _mini_doc(
        "2025-01-01T00:00:00+00:00",
        ["u0"],
        ["u1"],
        ["pyromancer"],
        ["berserker"],
        team0_won=True,
    )
    feats = history.h2h_features(doc)
    assert feats["h2h_pairs_with_history"] == 0.0
    assert feats["h2h_min_games_support"] == 0.0
    assert feats["h2h_mean_win_rate_team0"] == 0.5


def test_second_game_h2h_reflects_only_first_outcome():
    u0, u1 = "player-a", "player-b"
    history = RollingHistory()

    game1 = _mini_doc(
        "2025-01-01T00:00:00+00:00",
        [u0],
        [u1],
        ["pyromancer"],
        ["berserker"],
        team0_won=True,
    )
    pre1 = history.h2h_features(game1)
    assert pre1["h2h_pairs_with_history"] == 0.0
    history.observe(game1)

    game2 = _mini_doc(
        "2025-01-02T00:00:00+00:00",
        [u0],
        [u1],
        ["defender"],
        ["luminary"],
        team0_won=False,
    )
    pre2 = history.h2h_features(game2)
    assert pre2["h2h_pairs_with_history"] == 1.0
    assert pre2["h2h_min_games_support"] == 1.0
    expected = laplace_win_rate(1, 1)
    assert pre2["h2h_mean_win_rate_team0"] == expected

    history.observe(game2)
    games, wins = history._h2h[(u0, u1)]
    assert games == 2
    assert wins == 1


def test_synergy_not_updated_until_after_features():
    history = RollingHistory()
    doc = _mini_doc(
        "2025-01-01T00:00:00+00:00",
        ["a", "a2"],
        ["b", "b2"],
        ["pyromancer", "defender"],
        ["berserker", "luminary"],
        team0_won=True,
    )
    pre = history.synergy_features(doc)
    assert pre["team0_synergy_mean"] == 0.5
    assert pre["team1_synergy_mean"] == 0.5
    history.observe(doc)
    key = ("defender", "pyromancer")
    assert history._synergy[key][0] == 1


def test_weighted_h2h_uses_prior_games_only():
    u0, u1 = "player-a", "player-b"
    history = RollingHistory()
    game1 = _mini_doc(
        "2025-01-01T00:00:00+00:00",
        [u0],
        [u1],
        ["pyromancer"],
        ["berserker"],
        team0_won=True,
    )
    assert history.h2h_weighted_features(game1)["h2h_max_games_support"] == 0.0
    history.observe(game1)

    game2 = _mini_doc(
        "2025-01-02T00:00:00+00:00",
        [u0],
        [u1],
        ["defender"],
        ["luminary"],
        team0_won=False,
    )
    w = history.h2h_weighted_features(game2)
    assert w["h2h_max_games_support"] == 1.0
    assert w["h2h_frac_favor_team0"] == 1.0
