from __future__ import annotations

from typing import Any

from postgame_win_factors.normalize import parse_exact_date


def _find_team_key(players: dict[str, Any], team: str) -> str | None:
    target = team.upper()
    for key in players:
        if str(key).upper() == target:
            return str(key)
    return None


def validate_game(game: dict[str, Any]) -> tuple[bool, list[str]]:
    errors: list[str] = []

    if not game.get("counted"):
        errors.append("counted is not true")

    if game.get("game_mode") != "CAPTURE_THE_FLAG":
        errors.append("game_mode is not CAPTURE_THE_FLAG")

    addons = game.get("game_addons") or []
    if not isinstance(addons, list) or "PRIVATE_GAME" not in addons:
        errors.append("game_addons must include PRIVATE_GAME")

    winner = game.get("winner")
    if winner not in ("RED", "BLUE") and str(winner).upper() not in ("RED", "BLUE"):
        errors.append("winner must be RED or BLUE")

    players = game.get("players")
    if not isinstance(players, dict):
        errors.append("players must be an object")
        return False, errors

    for team in ("RED", "BLUE"):
        key = _find_team_key(players, team)
        if key is None:
            errors.append(f"missing players.{team}")
            continue
        roster = players[key]
        if not isinstance(roster, list):
            errors.append(f"players.{team} must be a list")
        elif len(roster) < 1:
            errors.append(f"players.{team} is empty")

    if parse_exact_date(game) is None:
        errors.append("exact_date missing or unparsable")

    for field in ("red_points", "blue_points"):
        if field not in game:
            errors.append(f"missing {field}")

    return len(errors) == 0, errors
