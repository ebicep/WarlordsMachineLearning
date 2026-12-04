from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pymongo import MongoClient

from postgame_win_factors.models import GameExportRecord
from postgame_win_factors.normalize import normalize_game_document, parse_exact_date, strip_location_traces
from postgame_win_factors.validate import validate_game

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SINCE = datetime(2026, 5, 15, tzinfo=timezone.utc)


def build_query(since: datetime) -> dict[str, Any]:
    return {
        "exact_date": {"$gte": since},
        "counted": True,
        "game_mode": "CAPTURE_THE_FLAG",
        "game_addons": "PRIVATE_GAME",
    }


def doc_to_export(raw: dict[str, Any], *, strip_traces: bool) -> GameExportRecord:
    game = normalize_game_document(raw)
    if strip_traces:
        game = strip_location_traces(game)
    valid, errors = validate_game(game)
    dt = parse_exact_date(game)
    game_id = None
    oid = raw.get("_id")
    if isinstance(oid, dict) and "$oid" in oid:
        game_id = str(oid["$oid"])
    elif oid is not None:
        game_id = str(oid)
    return GameExportRecord(
        export_valid=valid,
        export_errors=errors,
        game_id=game_id,
        exact_date=dt.isoformat() if dt else None,
        game=game,
    )


def export_games(
    uri: str,
    out_dir: Path,
    *,
    db_name: str,
    collection_name: str,
    since: datetime,
    strip_traces: bool = True,
    dry_run: bool = False,
    batch_size: int = 200,
) -> dict[str, Any]:
    client = MongoClient(uri)
    collection = client[db_name][collection_name]
    query = build_query(since)

    if dry_run:
        count = collection.count_documents(query)
        sample = collection.find_one(query, projection={"exact_date": 1})
        return {
            "dry_run": True,
            "row_count": count,
            "database": db_name,
            "collection": collection_name,
            "since": since.isoformat(),
            "sample_exact_date": str(sample.get("exact_date")) if sample else None,
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / "games.jsonl"
    valid_count = 0
    invalid_count = 0
    min_date: str | None = None
    max_date: str | None = None
    scanned = 0

    cursor = collection.find(query).batch_size(batch_size)
    with jsonl_path.open("w", encoding="utf-8") as handle:
        for raw in cursor:
            scanned += 1
            record = doc_to_export(raw, strip_traces=strip_traces)
            if record.export_valid:
                valid_count += 1
            else:
                invalid_count += 1
            if record.exact_date:
                if min_date is None or record.exact_date < min_date:
                    min_date = record.exact_date
                if max_date is None or record.exact_date > max_date:
                    max_date = record.exact_date
            handle.write(json.dumps(record.to_json(), default=str) + "\n")
            if scanned % 500 == 0:
                print(f"Exported {scanned} games...", file=sys.stderr)

    manifest = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "database": db_name,
        "collection": collection_name,
        "filter": {
            "since": since.isoformat(),
            "counted": True,
            "game_mode": "CAPTURE_THE_FLAG",
            "game_addons_contains": "PRIVATE_GAME",
        },
        "strip_traces": strip_traces,
        "row_count": scanned,
        "valid_count": valid_count,
        "invalid_count": invalid_count,
        "exact_date_min": min_date,
        "exact_date_max": max_date,
        "games_jsonl": str(jsonl_path.resolve()),
    }
    manifest_path = out_dir / "export_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path.resolve())
    return manifest


def parse_since(value: str) -> datetime:
    text = value.strip()
    if len(text) == 10:
        dt = datetime.fromisoformat(text)
        return dt.replace(tzinfo=timezone.utc)
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def main() -> None:
    load_dotenv(ROOT / ".env")

    parser = argparse.ArgumentParser(description="Export private CTF games from MongoDB to data/games.jsonl")
    parser.add_argument("--out", type=Path, default=ROOT / "data")
    parser.add_argument("--uri", default=os.environ.get("MONGODB_URI"), help="MongoDB URI (default: MONGODB_URI)")
    parser.add_argument("--db", default=os.environ.get("MONGODB_DB", "Warlords"))
    parser.add_argument("--collection", default=os.environ.get("MONGODB_COLLECTION", "Games_Information_CTF"))
    parser.add_argument("--since", default="2026-05-15", help="Include games on/after this UTC date (YYYY-MM-DD)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--no-strip-traces",
        action="store_true",
        help="Keep x_locations/z_locations in export",
    )
    args = parser.parse_args()

    if not args.uri:
        print("Set MONGODB_URI or pass --uri", file=sys.stderr)
        sys.exit(1)

    since = parse_since(args.since)
    try:
        manifest = export_games(
            args.uri,
            args.out,
            db_name=args.db,
            collection_name=args.collection,
            since=since,
            strip_traces=not args.no_strip_traces,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        print(f"Export failed: {exc}", file=sys.stderr)
        sys.exit(1)

    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
