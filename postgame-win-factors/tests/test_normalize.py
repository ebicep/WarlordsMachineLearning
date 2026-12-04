from __future__ import annotations

import json
from pathlib import Path

from postgame_win_factors.normalize import (
    coerce_uuid_string,
    normalize_game_document,
    parse_exact_date,
    player_uuid_str,
    strip_location_traces,
    unwrap_extended_json,
)
from postgame_win_factors.validate import validate_game

FIXTURE = Path(__file__).parent / "fixtures" / "minimal_ctf_game.json"


def load_fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_unwrap_number_long():
    assert unwrap_extended_json({"$numberLong": "182942"}) == 182942


def test_unwrap_uuid():
    raw = {"$uuid": "9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6"}
    assert unwrap_extended_json(raw) == "9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6"


def test_coerce_uuid_from_python_bytes_repr():
    # Same encoding as data/games.jsonl export for 9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6
    raw = "b'\\x90HT\\n\\xfd-O\\xa2\\x8a\\xea\\xb3\\xe1\\xc8\\xb0.\\xf6'"
    assert coerce_uuid_string(raw) == "9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6"


def test_player_uuid_str_bytes_repr_on_player_dict():
    player = {"uuid": "b'\\x90HT\\n\\xfd-O\\xa2\\x8a\\xea\\xb3\\xe1\\xc8\\xb0.\\xf6'"}
    assert player_uuid_str(player) == "9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6"


def test_normalize_fixture_valid():
    game = normalize_game_document(load_fixture())
    valid, errors = validate_game(game)
    assert valid, errors
    assert parse_exact_date(game) is not None
    red = game["players"]["RED"][0]
    assert red["total_damage"] == 182942
    assert player_uuid_str(red) == "9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6"


def test_strip_traces():
    game = normalize_game_document(load_fixture())
    game["players"]["RED"][0]["x_locations"] = "1,2,3"
    stripped = strip_location_traces(game)
    assert "x_locations" not in stripped["players"]["RED"][0]
