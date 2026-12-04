#!/usr/bin/env python3
"""Export counted experimental balance logs from Postgres to data/balances.jsonl."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from balance_win_probability.export_filters import build_export_query, export_filters_manifest
from balance_win_probability.models import BalanceExportRecord, compute_total_off
from balance_win_probability.validate import validate_balance_row


def _parse_iso_timestamp(text: str) -> datetime:
    normalized = text.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(normalized)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_json_field(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    if isinstance(value, str):
        return json.loads(value)
    return value


def normalize_database_url(url: str) -> str:
    """Accept postgresql:// URLs or Npgsql-style ConnectionStrings:DefaultConnection."""
    url = url.strip()
    if url.startswith(("postgresql://", "postgres://")):
        return url
    if ";" in url and "=" in url:
        mapping = {
            "host": "host",
            "port": "port",
            "database": "dbname",
            "username": "user",
            "user id": "user",
            "password": "password",
        }
        parts: list[str] = []
        for segment in url.split(";"):
            segment = segment.strip()
            if not segment or "=" not in segment:
                continue
            key, _, value = segment.partition("=")
            libpq_key = mapping.get(key.strip().lower())
            if libpq_key is None:
                continue
            value = value.strip().strip("'").strip('"')
            if " " in value:
                value = f"'{value}'"
            parts.append(f"{libpq_key}={value}")
        if parts:
            return " ".join(parts)
    return url


def connection_host_db(url: str) -> tuple[str | None, str | None]:
    if url.startswith(("postgresql://", "postgres://")):
        parsed = urlparse(url)
        return parsed.hostname, (parsed.path.lstrip("/") or None)
    host = None
    db = None
    for segment in url.split(";"):
        if "=" not in segment:
            continue
        key, _, value = segment.partition("=")
        key = key.strip().lower()
        value = value.strip().strip("'").strip('"')
        if key == "host":
            host = value
        elif key == "database":
            db = value
    return host, db


def row_to_export(
    balance_id: Any,
    game_id: Any,
    created_at: Any,
    balance_raw: Any,
    meta_raw: Any,
    input_raw: Any,
) -> BalanceExportRecord:
    errors: list[str] = []
    balance = parse_json_field(balance_raw)
    meta = parse_json_field(meta_raw) or {}
    input_doc = parse_json_field(input_raw) or {}

    if balance is None:
        balance = []
    if not isinstance(balance, list):
        errors.append("balance column is not a list")
        balance = []

    valid, team0_won, val_errors = validate_balance_row(balance, input_doc)
    errors.extend(val_errors)

    created_iso = (
        created_at.astimezone(timezone.utc).isoformat()
        if hasattr(created_at, "astimezone")
        else str(created_at)
    )

    total_off = compute_total_off(balance) if isinstance(balance, list) else 0

    return BalanceExportRecord(
        balance_id=str(balance_id),
        game_id=str(game_id) if game_id is not None else None,
        created_at=created_iso,
        total_off=total_off,
        balance=balance,
        meta=meta if isinstance(meta, dict) else {},
        input=input_doc if isinstance(input_doc, dict) else {},
        label={"team0_won": bool(team0_won) if team0_won is not None else False},
        export_valid=valid and team0_won is not None,
        export_errors=errors,
    )


def export(
    database_url: str,
    out_dir: Path,
    *,
    dry_run: bool = False,
    created_on: date | None = None,
    created_after: datetime | None = None,
    created_before: datetime | None = None,
) -> dict[str, Any]:
    query, query_params = build_export_query(
        created_on=created_on,
        created_after=created_after,
        created_before=created_before,
    )
    host, db = connection_host_db(database_url)
    date_filters = export_filters_manifest(
        created_on=created_on,
        created_after=created_after,
        created_before=created_before,
    )

    valid_count = 0
    invalid_count = 0
    min_created: str | None = None
    max_created: str | None = None

    conninfo = normalize_database_url(database_url)
    with psycopg.connect(conninfo) as conn:
        with conn.cursor() as cur:
            cur.execute(query, query_params)
            rows = cur.fetchall()
            colnames = [desc.name for desc in cur.description]

    if dry_run:
        return {
            "dry_run": True,
            "row_count": len(rows),
            "host": host,
            "database": db,
            **date_filters,
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / "balances.jsonl"

    with jsonl_path.open("w", encoding="utf-8") as handle:
        for row in rows:
            record = dict(zip(colnames, row))
            export = row_to_export(
                record["balance_id"],
                record.get("game_id"),
                record["created_at"],
                record["balance"],
                record["meta"],
                record["input"],
            )
            if export.export_valid:
                valid_count += 1
            else:
                invalid_count += 1
            created = export.created_at
            if min_created is None or created < min_created:
                min_created = created
            if max_created is None or created > max_created:
                max_created = created
            handle.write(json.dumps(export.to_json(), default=str) + "\n")

    manifest = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "host": host,
        "database": db,
        "row_count": len(rows),
        "valid_count": valid_count,
        "invalid_count": invalid_count,
        "created_at_min": min_created,
        "created_at_max": max_created,
        "balances_jsonl": str(jsonl_path.resolve()),
        **date_filters,
    }
    manifest_path = out_dir / "export_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path.resolve())
    return manifest


def main() -> None:
    load_dotenv(ROOT / ".env")

    parser = argparse.ArgumentParser(description="Export experimental balance logs to data/balances.jsonl")
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "data",
        help="Output directory (default: balance-win-probability/data)",
    )
    parser.add_argument(
        "--database-url",
        default=os.environ.get("BALANCER_DATABASE_URL"),
        help="PostgreSQL URL (default: BALANCER_DATABASE_URL env)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Query only; do not write files")
    parser.add_argument(
        "--created-on",
        type=date.fromisoformat,
        metavar="YYYY-MM-DD",
        help="UTC calendar day on created_at (half-open [day, next day))",
    )
    parser.add_argument(
        "--created-after",
        type=_parse_iso_timestamp,
        metavar="ISO8601",
        help="Include rows with created_at >= this instant (UTC if no offset)",
    )
    parser.add_argument(
        "--created-before",
        type=_parse_iso_timestamp,
        metavar="ISO8601",
        help="Include rows with created_at < this instant (UTC if no offset)",
    )
    args = parser.parse_args()

    if not args.database_url:
        print("Set BALANCER_DATABASE_URL or pass --database-url", file=sys.stderr)
        sys.exit(1)

    try:
        manifest = export(
            args.database_url,
            args.out,
            dry_run=args.dry_run,
            created_on=args.created_on,
            created_after=args.created_after,
            created_before=args.created_before,
        )
    except psycopg.Error as exc:
        print(f"Database error: {exc}", file=sys.stderr)
        sys.exit(1)

    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
