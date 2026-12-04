"""Optional created_at filters for experimental_balance_log export SQL."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

QUERY_FILE = Path(__file__).resolve().parent / "export_query.sql"


def load_export_query_base() -> str:
    return QUERY_FILE.read_text(encoding="utf-8")


def build_export_query(
    *,
    created_on: date | None = None,
    created_after: datetime | None = None,
    created_before: datetime | None = None,
) -> tuple[str, list[Any]]:
    """Append optional UTC ``created_at`` filters before ORDER BY."""
    sql = load_export_query_base().strip()
    if sql.endswith(";"):
        sql = sql[:-1].rstrip()

    clauses: list[str] = []
    params: list[Any] = []

    if created_on is not None:
        start = datetime(created_on.year, created_on.month, created_on.day, tzinfo=timezone.utc)
        end = start + timedelta(days=1)
        clauses.append("created_at >= %s AND created_at < %s")
        params.extend([start, end])

    if created_after is not None:
        after = created_after if created_after.tzinfo else created_after.replace(tzinfo=timezone.utc)
        clauses.append("created_at >= %s")
        params.append(after)

    if created_before is not None:
        before = created_before if created_before.tzinfo else created_before.replace(tzinfo=timezone.utc)
        clauses.append("created_at < %s")
        params.append(before)

    if clauses:
        marker = "\nORDER BY created_at"
        if marker not in sql:
            raise RuntimeError("export_query.sql must end with ORDER BY created_at")
        sql = sql.replace(marker, "\n  AND " + "\n  AND ".join(clauses) + marker)

    return sql, params


def export_filters_manifest(
    *,
    created_on: date | None,
    created_after: datetime | None,
    created_before: datetime | None,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if created_on is not None:
        out["created_on_utc"] = created_on.isoformat()
    if created_after is not None:
        out["created_after"] = (
            created_after if created_after.tzinfo else created_after.replace(tzinfo=timezone.utc)
        ).isoformat()
    if created_before is not None:
        out["created_before"] = (
            created_before if created_before.tzinfo else created_before.replace(tzinfo=timezone.utc)
        ).isoformat()
    return out
