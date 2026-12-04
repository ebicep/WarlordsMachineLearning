from __future__ import annotations

from itertools import combinations
from typing import Any

from balance_win_probability.features import SPEC_NAMES


def laplace_win_rate(wins: int, games: int) -> float:
    return (wins + 1) / (games + 2)


def _player_uuids(team: dict[str, Any]) -> list[str]:
    uuids: list[str] = []
    for spec in team.get("specs") or []:
        uid = spec.get("uuid")
        if uid is not None:
            uuids.append(str(uid))
    return uuids


def _team_specs(team: dict[str, Any]) -> list[str]:
    specs: list[str] = []
    for spec in team.get("specs") or []:
        name = str(spec.get("spec", "")).lower()
        if name:
            specs.append(name)
    return specs


def _spec_pair_key(a: str, b: str) -> tuple[str, str]:
    a_l, b_l = a.lower(), b.lower()
    return (a_l, b_l) if a_l <= b_l else (b_l, a_l)


class RollingHistory:
    """Chronological state for H2H (team0 player vs team1 player) and same-team spec-pair synergy."""

    def __init__(self) -> None:
        self._h2h: dict[tuple[str, str], tuple[int, int]] = {}
        self._synergy: dict[tuple[str, str], tuple[int, int]] = {}

    def _h2h_cross_pair_games_wins(self, doc: dict[str, Any]) -> list[tuple[int, int]]:
        balance = doc["balance"]
        team0, team1 = balance[0], balance[1]
        pairs: list[tuple[int, int]] = []
        for u in _player_uuids(team0):
            for v in _player_uuids(team1):
                pairs.append(self._h2h.get((u, v), (0, 0)))
        return pairs

    def h2h_features(self, doc: dict[str, Any]) -> dict[str, float]:
        pairs = self._h2h_cross_pair_games_wins(doc)
        if not pairs:
            return {
                "h2h_mean_win_rate_team0": 0.5,
                "h2h_min_games_support": 0.0,
                "h2h_pairs_with_history": 0.0,
            }

        rates: list[float] = []
        min_games = float("inf")
        pairs_with_history = 0
        for games, wins in pairs:
            rates.append(laplace_win_rate(wins, games))
            if games > 0:
                pairs_with_history += 1
            min_games = min(min_games, games)

        return {
            "h2h_mean_win_rate_team0": float(sum(rates) / len(rates)),
            "h2h_min_games_support": float(0.0 if min_games == float("inf") else min_games),
            "h2h_pairs_with_history": float(pairs_with_history),
        }

    def h2h_weighted_features(self, doc: dict[str, Any], *, games_cap: int = 20) -> dict[str, float]:
        pairs = self._h2h_cross_pair_games_wins(doc)
        if not pairs:
            return {
                "h2h_weighted_mean_team0": 0.5,
                "h2h_max_rate_team0": 0.5,
                "h2h_frac_favor_team0": 0.0,
                "h2h_max_games_support": 0.0,
            }

        rates: list[float] = []
        weights: list[float] = []
        max_games = 0
        for games, wins in pairs:
            rate = laplace_win_rate(wins, games)
            rates.append(rate)
            weights.append(float(min(games, games_cap)))
            max_games = max(max_games, games)

        total_w = sum(weights)
        if total_w <= 0:
            weighted_mean = float(sum(rates) / len(rates))
        else:
            weighted_mean = float(sum(r * w for r, w in zip(rates, weights)) / total_w)

        favor = sum(1 for r in rates if r > 0.5) / len(rates)

        return {
            "h2h_weighted_mean_team0": weighted_mean,
            "h2h_max_rate_team0": float(max(rates)),
            "h2h_frac_favor_team0": float(favor),
            "h2h_max_games_support": float(max_games),
        }

    def _synergy_mean_for_team(self, team: dict[str, Any]) -> tuple[float, float]:
        specs = _team_specs(team)
        if len(specs) < 2:
            return 0.5, 0.5

        rates: list[float] = []
        for a, b in combinations(specs, 2):
            key = _spec_pair_key(a, b)
            games, wins = self._synergy.get(key, (0, 0))
            rates.append(laplace_win_rate(wins, games))
        if not rates:
            return 0.5, 0.5
        return float(sum(rates) / len(rates)), float(max(rates))

    def synergy_features(self, doc: dict[str, Any]) -> dict[str, float]:
        balance = doc["balance"]
        team0, team1 = balance[0], balance[1]
        mean0, max0 = self._synergy_mean_for_team(team0)
        mean1, max1 = self._synergy_mean_for_team(team1)
        return {
            "team0_synergy_mean": mean0,
            "team1_synergy_mean": mean1,
            "delta_synergy_mean": mean0 - mean1,
            "delta_synergy_max": max0 - max1,
        }

    def features_for_doc(self, doc: dict[str, Any]) -> dict[str, float]:
        return {**self.h2h_features(doc), **self.synergy_features(doc)}

    def observe(self, doc: dict[str, Any]) -> None:
        balance = doc["balance"]
        team0, team1 = balance[0], balance[1]
        label = doc.get("label") or {}
        team0_won = bool(label.get("team0_won", False))

        for u in _player_uuids(team0):
            for v in _player_uuids(team1):
                games, wins = self._h2h.get((u, v), (0, 0))
                games += 1
                if team0_won:
                    wins += 1
                self._h2h[(u, v)] = (games, wins)

        for team_idx, team in enumerate((team0, team1)):
            team_won = team0_won if team_idx == 0 else not team0_won
            specs = _team_specs(team)
            if len(specs) < 2:
                continue
            for a, b in combinations(specs, 2):
                key = _spec_pair_key(a, b)
                games, wins = self._synergy.get(key, (0, 0))
                games += 1
                if team_won:
                    wins += 1
                self._synergy[key] = (games, wins)


def sort_docs_chronologically(docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(docs, key=lambda d: str(d.get("created_at", "")))


H2H_FEATURE_NAMES = (
    "h2h_mean_win_rate_team0",
    "h2h_min_games_support",
    "h2h_pairs_with_history",
)

H2H_WEIGHTED_FEATURE_NAMES = (
    "h2h_weighted_mean_team0",
    "h2h_max_rate_team0",
    "h2h_frac_favor_team0",
    "h2h_max_games_support",
)

SYNERGY_FEATURE_NAMES = (
    "team0_synergy_mean",
    "team1_synergy_mean",
    "delta_synergy_mean",
    "delta_synergy_max",
)

# Exported for tests
SPEC_NAMES_LIST = SPEC_NAMES
