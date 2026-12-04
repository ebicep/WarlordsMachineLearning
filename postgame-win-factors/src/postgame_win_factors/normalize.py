from __future__ import annotations

import ast
import uuid
from datetime import datetime, timezone
from typing import Any


def _parse_number(value: Any) -> int | float:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        try:
            if "." in value:
                return float(value)
            return int(value)
        except ValueError:
            return 0
    return 0


def unwrap_extended_json(value: Any) -> Any:
    """Recursively convert Mongo extended JSON to plain Python."""
    if value is None:
        return None
    if isinstance(value, list):
        return [unwrap_extended_json(item) for item in value]
    if isinstance(value, dict):
        if len(value) == 1:
            key = next(iter(value))
            inner = value[key]
            if key == "$numberLong":
                return int(str(inner))
            if key == "$numberInt":
                return int(inner)
            if key == "$numberDouble":
                return float(inner)
            if key == "$oid":
                return str(inner)
            if key == "$date":
                if isinstance(inner, dict) and "$numberLong" in inner:
                    ms = int(inner["$numberLong"])
                    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).isoformat()
                if isinstance(inner, (int, float)):
                    return datetime.fromtimestamp(float(inner) / 1000.0, tz=timezone.utc).isoformat()
                return str(inner)
            if key == "$uuid":
                return str(inner)
            if key == "$binary":
                if isinstance(inner, dict) and "base64" in inner:
                    return inner["base64"]
                return str(inner)
        return {k: unwrap_extended_json(v) for k, v in value.items()}
    return value


def normalize_game_document(doc: dict[str, Any]) -> dict[str, Any]:
    return unwrap_extended_json(doc)


def parse_exact_date(game: dict[str, Any]) -> datetime | None:
    raw = game.get("exact_date")
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, str):
        text = raw.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _uuid_from_python_bytes_repr(text: str) -> str | None:
    """Exports sometimes store Mongo UUID bytes as a ``b'...'`` string literal."""
    stripped = text.strip()
    if not (stripped.startswith("b'") or stripped.startswith('b"')):
        return None
    try:
        raw = ast.literal_eval(stripped)
    except (SyntaxError, ValueError):
        return None
    if not isinstance(raw, (bytes, bytearray)) or len(raw) != 16:
        return None
    return str(uuid.UUID(bytes=bytes(raw)))


def coerce_uuid_string(value: Any) -> str | None:
    """Normalize a player id to canonical lowercase UUID text when possible."""
    if value is None:
        return None
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (bytes, bytearray)) and len(value) == 16:
        return str(uuid.UUID(bytes=bytes(value)))
    if isinstance(value, str):
        text = value.strip()
        try:
            return str(uuid.UUID(text))
        except ValueError:
            decoded = _uuid_from_python_bytes_repr(text)
            if decoded is not None:
                return decoded
        return None
    if isinstance(value, dict):
        if "$uuid" in value:
            return coerce_uuid_string(value["$uuid"])
        if "$binary" in value:
            inner = value["$binary"]
            if isinstance(inner, dict) and "base64" in inner:
                return str(inner["base64"])
    return None


def player_uuid_str(player: dict[str, Any]) -> str | None:
    uid = player.get("uuid")
    coerced = coerce_uuid_string(uid)
    if coerced is not None:
        return coerced
    if uid is not None:
        return str(uid)
    return None


def strip_location_traces(game: dict[str, Any]) -> dict[str, Any]:
    game = {**game}
    players = game.get("players")
    if not isinstance(players, dict):
        return game
    new_players: dict[str, Any] = {}
    for team_key, roster in players.items():
        if not isinstance(roster, list):
            new_players[team_key] = roster
            continue
        cleaned = []
        for player in roster:
            if not isinstance(player, dict):
                cleaned.append(player)
                continue
            p = {k: v for k, v in player.items() if k not in ("x_locations", "z_locations")}
            cleaned.append(p)
        new_players[team_key] = cleaned
    game["players"] = new_players
    return game


def coerce_int(value: Any) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(float(value))
        except ValueError:
            return 0
    if isinstance(value, dict) and "$numberLong" in value:
        return int(value["$numberLong"])
    return _parse_number(value) if value is not None else 0
