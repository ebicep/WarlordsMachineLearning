"""Derive RED/BLUE outcome from experimental balance export rows."""

from __future__ import annotations

import uuid
from typing import Any


def _uuid_from_value(value: Any) -> uuid.UUID | None:
    if value is None:
        return None
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return None


def team0_uuids(balance: list[dict[str, Any]]) -> set[uuid.UUID]:
    if not balance:
        return set()
    uuids: set[uuid.UUID] = set()
    for spec in balance[0].get("specs") or []:
        parsed = _uuid_from_value(spec.get("uuid"))
        if parsed is not None:
            uuids.add(parsed)
    return uuids


def red_won_from_balance_input(
    balance: list[dict[str, Any]],
    input_doc: dict[str, Any],
) -> bool | None:
    """
    Return whether RED (balance[1]) won, using input winners aligned to team index 0 (BLUE).

    Mirrors balance-win-probability ``validate_balance_row`` team0_won logic; RED wins when team0 lost.
    """
    if len(balance) != 2 or not isinstance(input_doc, dict):
        return None

    winners: set[uuid.UUID] = set()
    losers: set[uuid.UUID] = set()
    for side, bucket in (("winners", winners), ("losers", losers)):
        lines = input_doc.get(side)
        if not isinstance(lines, list):
            return None
        for line in lines:
            if not isinstance(line, dict):
                return None
            parsed = _uuid_from_value(line.get("uuid"))
            if parsed is None:
                return None
            bucket.add(parsed)

    roster: set[uuid.UUID] = set()
    for team in balance:
        for spec in team.get("specs") or []:
            parsed = _uuid_from_value(spec.get("uuid"))
            if parsed is not None:
                roster.add(parsed)

    if not roster or (winners | losers) != roster:
        return None

    team0 = team0_uuids(balance)
    if not team0 or not winners:
        return None

    team0_all_winners = team0 <= winners
    team1_all_losers = (roster - team0) <= losers if losers else False
    if team0_all_winners and team1_all_losers:
        return False

    team0_all_losers = team0 <= losers if losers else False
    team1_all_winners = (roster - team0) <= winners
    if team0_all_losers and team1_all_winners:
        return True

    return None


def red_won_from_export_row(row: dict[str, Any]) -> bool | None:
    label = row.get("label") or {}
    if row.get("export_valid") and isinstance(label.get("team0_won"), bool):
        return not bool(label["team0_won"])
    balance = row.get("balance")
    input_doc = row.get("input")
    if isinstance(balance, list) and isinstance(input_doc, dict):
        return red_won_from_balance_input(balance, input_doc)
    return None
