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


def roster_uuids(balance: list[dict[str, Any]]) -> set[uuid.UUID]:
    uuids: set[uuid.UUID] = set()
    for team in balance:
        for spec in team.get("specs") or []:
            parsed = _uuid_from_value(spec.get("uuid"))
            if parsed is not None:
                uuids.add(parsed)
    return uuids


def team0_uuids(balance: list[dict[str, Any]]) -> set[uuid.UUID]:
    if not balance:
        return set()
    uuids: set[uuid.UUID] = set()
    for spec in balance[0].get("specs") or []:
        parsed = _uuid_from_value(spec.get("uuid"))
        if parsed is not None:
            uuids.add(parsed)
    return uuids


def input_player_uuids(input_doc: dict[str, Any]) -> tuple[set[uuid.UUID], set[uuid.UUID], list[str]]:
    errors: list[str] = []
    winners: set[uuid.UUID] = set()
    losers: set[uuid.UUID] = set()

    for side, bucket in (("winners", winners), ("losers", losers)):
        lines = input_doc.get(side)
        if not isinstance(lines, list):
            errors.append(f"input.{side} must be a list")
            continue
        for line in lines:
            if not isinstance(line, dict):
                errors.append(f"input.{side} line must be an object")
                continue
            parsed = _uuid_from_value(line.get("uuid"))
            if parsed is None:
                errors.append(f"input.{side} has invalid uuid")
                continue
            if parsed in bucket:
                errors.append(f"duplicate uuid in input.{side}: {parsed}")
            bucket.add(parsed)

    overlap = winners & losers
    if overlap:
        errors.append(f"uuid appears in both winners and losers: {overlap.pop()}")

    return winners, losers, errors


def validate_balance_row(
    balance: Any,
    input_doc: Any,
) -> tuple[bool, bool | None, list[str]]:
    """
    Returns (export_valid, team0_won, errors).
    team0_won is None when validation fails.
    """
    errors: list[str] = []

    if not isinstance(balance, list):
        return False, None, ["balance must be a JSON array of teams"]

    if len(balance) != 2:
        errors.append(f"balance must contain exactly 2 teams, got {len(balance)}")
        return False, None, errors

    if not isinstance(input_doc, dict):
        errors.append("input must be a JSON object")
        return False, None, errors

    roster = roster_uuids(balance)
    if not roster:
        errors.append("balance has no player uuids")
        return False, None, errors

    winners, losers, input_errors = input_player_uuids(input_doc)
    errors.extend(input_errors)

    outcome = winners | losers
    if outcome != roster:
        missing = roster - outcome
        extra = outcome - roster
        if missing:
            errors.append(f"outcome missing roster uuids: {len(missing)}")
        if extra:
            errors.append(f"outcome has uuids not in roster: {len(extra)}")

    team0 = team0_uuids(balance)
    if team0 and winners:
        team0_all_winners = team0 <= winners
        team1_all_losers = (roster - team0) <= losers if losers else False
        if team0_all_winners and team1_all_losers:
            return len(errors) == 0, True, errors
        team0_all_losers = team0 <= losers if losers else False
        team1_all_winners = (roster - team0) <= winners
        if team0_all_losers and team1_all_winners:
            return len(errors) == 0, False, errors
        errors.append("winners/losers do not align with team index 0 vs 1")

    return len(errors) == 0, None, errors
