from __future__ import annotations

from datetime import date, datetime, timezone

from balance_win_probability.export_filters import build_export_query


def test_build_export_query_created_on():
    sql, params = build_export_query(created_on=date(2026, 11, 8))
    assert "created_at >= %s AND created_at < %s" in sql
    assert len(params) == 2
    assert params[0] == datetime(2026, 11, 8, tzinfo=timezone.utc)
    assert params[1] == datetime(2026, 11, 9, tzinfo=timezone.utc)
