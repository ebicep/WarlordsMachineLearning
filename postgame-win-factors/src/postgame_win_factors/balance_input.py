"""Parse posted Balancer API balance JSON into RED/BLUE rosters."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from postgame_win_factors.normalize import coerce_uuid_string


def normalize_player_id(player_id: str) -> str:
    coerced = coerce_uuid_string(player_id)
    if coerced is not None:
        return coerced
    return str(player_id)


def _parse_iso_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        text = value.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _balance_teams(doc: dict[str, Any]) -> list[dict[str, Any]]:
    if isinstance(doc.get("balance"), list):
        return doc["balance"]
    if isinstance(doc.get("teamBalance"), list):
        return doc["teamBalance"]
    data = doc.get("data")
    if isinstance(data, dict) and isinstance(data.get("balance"), list):
        return data["balance"]
    return []


def _looks_like_team_roster(team: Any) -> bool:
    return isinstance(team, dict) and isinstance(team.get("specs"), list)


def coerce_balance_document(raw: Any) -> dict[str, Any]:
    """
    Accept full posted payloads, ``{"balance": [team0, team1]}``, or a bare two-team array.
    """
    if isinstance(raw, list):
        if len(raw) < 2 or not _looks_like_team_roster(raw[0]) or not _looks_like_team_roster(raw[1]):
            raise ValueError(
                "Balance JSON array must be [BLUE team, RED team], each with a specs list "
                "(Balancer balance[0]/balance[1] order)."
            )
        return {"balance": raw}

    if not isinstance(raw, dict):
        raise ValueError("Balance JSON must be an object or a two-team array.")

    teams = _balance_teams(raw)
    if len(teams) >= 2:
        return raw

    raise ValueError(
        "Balance JSON needs balance[0] and balance[1] (or teamBalance), "
        "or a top-level array of two teams with specs."
    )


def _team_uuids(team: dict[str, Any], *, include_off: bool = False) -> list[str]:
    ids: list[str] = []
    for spec in team.get("specs") or []:
        if not isinstance(spec, dict):
            continue
        if spec.get("off") and not include_off:
            continue
        uid = spec.get("uuid")
        if uid is None:
            continue
        ids.append(normalize_player_id(str(uid)))
    return ids


def parse_posted_balance(
    doc: dict[str, Any] | list[Any],
    *,
    include_off: bool = False,
) -> tuple[list[str], list[str], datetime | None, dict[str, Any]]:
    """
    Extract rosters from a posted balance payload.

    Balancer ``ExperimentalBalanceResponse`` order is ``balance[0]`` = BLUE,
    ``balance[1]`` = RED (see ``BuildTeamBalance`` in BalancerAPI).

    ``doc`` may also be the bare ``balance`` array only (no ``balance_id`` / wrapper).
    """
    doc = coerce_balance_document(doc)
    teams = _balance_teams(doc)
    if len(teams) < 2:
        raise ValueError("Balance JSON must include balance[0] and balance[1] (or teamBalance).")

    blue = _team_uuids(teams[0], include_off=include_off)
    red = _team_uuids(teams[1], include_off=include_off)
    if not red or not blue:
        raise ValueError("Each balance team needs at least one non-off player UUID in specs.")

    meta = doc.get("meta") or {}
    before = _parse_iso_datetime(doc.get("created_at"))
    if before is None:
        before = _parse_iso_datetime(meta.get("time"))

    meta_out = {
        "balance_id": doc.get("balance_id") or doc.get("balanceId"),
        "team_mapping": {"balance_0": "BLUE", "balance_1": "RED"},
        "blue_count": len(blue),
        "red_count": len(red),
    }
    return red, blue, before, meta_out
