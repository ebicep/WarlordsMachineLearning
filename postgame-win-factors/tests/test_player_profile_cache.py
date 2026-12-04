from __future__ import annotations

import json
from pathlib import Path

from postgame_win_factors.player_profile_cache import cache_matches_source, load_or_build_player_profiles
from postgame_win_factors.player_profiles import PlayerProfileStore, build_player_profiles
from test_features import _export_doc
from test_pregame_predict import FIXTURE

BASE = json.loads(FIXTURE.read_text(encoding="utf-8"))


def _mini_docs() -> list[dict]:
    return [
        _export_doc(BASE, winner="RED", date="2026-06-01T12:00:00+00:00", red_pts=1400, blue_pts=1300),
        _export_doc(BASE, winner="BLUE", date="2026-06-02T12:00:00+00:00", red_pts=1200, blue_pts=1450),
    ]


def test_profile_dump_round_trip():
    docs = _mini_docs()
    a = build_player_profiles(docs, no_mercy=False)
    b = PlayerProfileStore.from_dump(a.to_dump())
    uuid = "9048540a-fd2d-4fa2-8aea-b3e1c8b02ef6"
    assert a.games_played(uuid) == b.games_played(uuid)
    assert a.mean(uuid, "total_kills") == b.mean(uuid, "total_kills")


def test_cache_hit_on_second_load(tmp_path: Path):
    data = tmp_path / "games.jsonl"
    data.write_text("\n".join(json.dumps(d) for d in _mini_docs()), encoding="utf-8")
    cache = tmp_path / "player_profiles.json"

    _, first = load_or_build_player_profiles(data_path=data, cache_path=cache, no_mercy=False)
    assert first == "rebuilt"

    _, second = load_or_build_player_profiles(data_path=data, cache_path=cache, no_mercy=False)
    assert second == "cache"


def test_cache_invalidates_when_data_changes(tmp_path: Path):
    data = tmp_path / "games.jsonl"
    cache = tmp_path / "player_profiles.json"
    data.write_text("\n".join(json.dumps(d) for d in _mini_docs()), encoding="utf-8")
    load_or_build_player_profiles(data_path=data, cache_path=cache, no_mercy=False)

    cached = json.loads(cache.read_text(encoding="utf-8"))
    assert cache_matches_source(cached, data, no_mercy=False)

    data.write_text(data.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert not cache_matches_source(cached, data, no_mercy=False)
