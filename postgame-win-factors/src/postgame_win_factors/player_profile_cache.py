"""On-disk cache for full-dataset player career averages."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from postgame_win_factors.dataset import default_data_path, load_jsonl
from postgame_win_factors.player_profiles import PlayerProfileStore, build_player_profiles

ProfileBuildSource = Literal["cache", "rebuilt", "live"]

PROFILE_CACHE_VERSION = 1


def default_profiles_cache_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "player_profiles.json"


def data_source_fingerprint(data_path: Path) -> dict[str, Any]:
    resolved = data_path.resolve()
    stat = resolved.stat()
    return {
        "path": str(resolved),
        "size_bytes": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
    }


def cache_matches_source(cache_doc: dict[str, Any], data_path: Path, *, no_mercy: bool) -> bool:
    if cache_doc.get("format_version") != PROFILE_CACHE_VERSION:
        return False
    if bool(cache_doc.get("no_mercy")) != bool(no_mercy):
        return False
    if not data_path.is_file():
        return False
    current = data_source_fingerprint(data_path)
    stored = cache_doc.get("source_data") or {}
    return (
        str(stored.get("path")) == current["path"]
        and int(stored.get("size_bytes") or -1) == current["size_bytes"]
        and int(stored.get("mtime_ns") or -1) == current["mtime_ns"]
    )


def read_player_profile_cache(cache_path: Path) -> dict[str, Any] | None:
    if not cache_path.is_file():
        return None
    try:
        return json.loads(cache_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def write_player_profile_cache(
    store: PlayerProfileStore,
    cache_path: Path,
    *,
    data_path: Path,
    no_mercy: bool,
) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "format_version": PROFILE_CACHE_VERSION,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "no_mercy": no_mercy,
        "source_data": data_source_fingerprint(data_path),
        "player_count": len(store.to_dump().get("counts") or {}),
        "store": store.to_dump(),
    }
    cache_path.write_text(json.dumps(doc, indent=2), encoding="utf-8")


def load_or_build_player_profiles(
    *,
    data_path: Path | None = None,
    no_mercy: bool = True,
    before: datetime | None = None,
    cache_path: Path | None = None,
    rebuild: bool = False,
    use_cache: bool = True,
) -> tuple[PlayerProfileStore, ProfileBuildSource]:
    """Full export profiles: load cache when fresh, else scan games.jsonl.

    With a ``before`` cutoff, always rescan the export (leakage-safe); cache is not used.
    """
    data_path = data_path or default_data_path()
    cache_path = cache_path or default_profiles_cache_path()

    if before is not None:
        docs = load_jsonl(data_path, valid_only=True)
        return build_player_profiles(docs, no_mercy=no_mercy, before=before), "live"

    if use_cache and not rebuild:
        cached = read_player_profile_cache(cache_path)
        if cached is not None and cache_matches_source(cached, data_path, no_mercy=no_mercy):
            store = PlayerProfileStore.from_dump(cached["store"])
            return store, "cache"

    docs = load_jsonl(data_path, valid_only=True)
    store = build_player_profiles(docs, no_mercy=no_mercy, before=None)
    if use_cache:
        write_player_profile_cache(store, cache_path, data_path=data_path, no_mercy=no_mercy)
    return store, "rebuilt"


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Build or refresh data/player_profiles.json from games.jsonl")
    parser.add_argument("--data", type=Path, default=None, help="games.jsonl (default: data/games.jsonl)")
    parser.add_argument("--profiles", type=Path, default=None, help="Output cache (default: data/player_profiles.json)")
    parser.add_argument("--include-mercy", action="store_true", help="Include no-mercy blowouts in averages")
    args = parser.parse_args()

    data_path = args.data or default_data_path()
    cache_path = args.profiles or default_profiles_cache_path()
    no_mercy = not args.include_mercy

    docs = load_jsonl(data_path, valid_only=True)
    store = build_player_profiles(docs, no_mercy=no_mercy, before=None)
    write_player_profile_cache(store, cache_path, data_path=data_path, no_mercy=no_mercy)
    dump = store.to_dump()
    print(
        json.dumps(
            {
                "profiles_path": str(cache_path.resolve()),
                "data_path": str(data_path.resolve()),
                "player_count": len(dump.get("counts") or {}),
                "field_games": dump.get("field_games"),
                "no_mercy_filter": no_mercy,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
