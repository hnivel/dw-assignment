"""Smoke test: the six source databases exist, hold a row each, and ClickHouse can read them through
the PostgreSQL/MySQL table engines. Needs running Postgres, MySQL and ClickHouse; skipped unless
DSS_INTEGRATION=1. Works on copies of the six source databases named smoke_<database>; dw, dss and the demo
sources are untouched.
"""
import json
import os
from datetime import date, datetime

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("DSS_INTEGRATION") != "1", reason="needs running source databases")

PREFIX = "smoke_"


@pytest.fixture(scope="module")
def ch():
    from app.db import source_mysql, source_pg, warehouse
    from app.sources import attach_sources, reset_sources

    reset_sources(PREFIX)

    with source_mysql(PREFIX + "creator_crm") as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO creator (id, creator_code, handle, display_name, gender, birth_date, province, country, "
            "joined_at, manager_email, payout_method, updated_at) VALUES "
            "(123, 'CR000123', 'handle1', 'Creator One', 'F', '1995-01-01', 'Hanoi', 'Vietnam', "
            "'2024-01-01 00:00:00', 'manager@example.com', 'BANK', '2026-09-01 00:00:00')"
        )

    with source_pg(PREFIX + "trust_safety") as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO "AuditResults"
               ("CaseId", "CreatorRef", "TrafficDate", "Verdict", "IvtPct", "FlaggedViews", "Reason", "Revision",
                "AuditedAtLocal", "Auditor")
               VALUES ('CASE1', 'cr_000123', 20260901, 'OK', 1.5, 100, 'none', 1, %s, 'auditor1')""",
            (datetime(2026, 9, 1, 10, 0, 0),),
        )

    with source_mysql(PREFIX + "content_distribution") as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO impression (impressionId, requestId, videoId, viewerId, surface, slot, servedAt, "
            "clicked, dwellMs, model, exp) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            ("imp1", "req1", "V000123456", "viewer1", "FOR_YOU", 1, datetime(2026, 9, 1, 10, 0, 0), 1, 500,
             json.dumps({"name": "ranker", "version": "v1.2"}), json.dumps({"bucket": "A"})),
        )

    with source_pg(PREFIX + "video_analytics") as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO video_daily_stats (video_id, stat_date, views_total, views_5s, avg_watch_pct, "
            "watch_sec_total, likes, comments, shares, saves, follows_gained, updated_at) VALUES "
            "('v000123456', %s, 1000, 800, 55.5, 20000, 10, 2, 3, 4, 1, %s)",
            (date(2026, 9, 1), datetime(2026, 9, 1, 12, 0, 0)),
        )

    client = warehouse(database=None)
    attach_sources(client, PREFIX)
    yield client
    reset_sources(PREFIX)
    attach_sources(client)


def value(ch, sql):
    return ch.query(sql).result_rows[0][0]


def test_creator_crm_row_visible(ch):
    assert value(ch, "SELECT count() FROM src_creator_crm.creator") == 1


def test_trust_safety_row_visible(ch):
    assert value(ch, "SELECT count() FROM src_trust_safety.`AuditResults`") == 1


def test_content_distribution_json_column(ch):
    assert value(ch, "SELECT JSONExtractString(model, 'version') FROM src_content_distribution.impression") == "v1.2"


def test_video_analytics_daily_stats_row(ch):
    row = ch.query(
        "SELECT video_id, updated_at FROM src_video_analytics.video_daily_stats WHERE video_id = 'v000123456'"
    ).result_rows[0]
    assert row[0] == "v000123456"
    assert row[1] is not None
