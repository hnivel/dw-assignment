"""ETL from the six sources to the core star schema, on hand-made source rows (fixtures/etl/<database>.sql).

Batches: A as of 3 Feb 2026, B as of 3 Mar (after CRM promotes CR000123 to Gold on 15 Feb, February views
arrive, Finance sends January), C as of 3 Apr (after Finance re-sends January), C again, D as of 1 May (after
CR000150, still NEW, moves to Silver on 20 Mar). Checks the numbers of slides 19 to 22, the retry of rejected rows,
the month swap, the layer reconciliation and that a rerun changes nothing.
Needs running ClickHouse, PostgreSQL and MySQL; skipped unless DSS_INTEGRATION=1. Uses the ClickHouse database
dw_etl_check and source databases check_<database>; dw, dss and the demo sources are untouched.
"""
import os
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("DSS_INTEGRATION") != "1", reason="needs running databases")

DATABASE = "dw_etl_check"
PREFIX = "check_"
FIXTURES = Path(__file__).parent / "fixtures" / "etl"
BATCH_A = datetime(2026, 2, 3, 12, tzinfo=timezone.utc)
BATCH_B = datetime(2026, 3, 3, 12, tzinfo=timezone.utc)
BATCH_C = datetime(2026, 4, 3, 12, tzinfo=timezone.utc)
BATCH_D = datetime(2026, 5, 1, 12, tzinfo=timezone.utc)


def execute(database: str, *sqls: str) -> None:
    from app.db import source_mysql, source_pg
    from app.sources import SOURCES

    engine = next(e for e, name in SOURCES.values() if name == database)
    connect = source_pg if engine == "postgresql" else source_mysql
    with connect(PREFIX + database) as conn, conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)


def before_batch_b() -> None:
    execute("creator_crm", "UPDATE contract SET tier_name = 'Gold', updated_at = '2026-02-15 10:00:00' "
                           "WHERE contract_id = 'CT-123'")
    execute("video_analytics",
            "INSERT INTO video_daily_stats (video_id, stat_date, views_total, views_5s, updated_at) VALUES "
            "('v000000077', '2026-02-14', 1200, 1000, '2026-02-15 01:00:00+00'), "
            "('v000000077', '2026-02-16', 1500, 1300, '2026-02-17 01:00:00+00'), "
            "('v000000205', '2026-02-14', 800, 600, '2026-02-15 01:00:00+00'), "
            "('v000000205', '2026-02-16', 700, 500, '2026-02-17 01:00:00+00')",
            "INSERT INTO play_events (event_id, video_id, creator_id, viewer_hash, event_ts, watch_sec, video_len_sec, "
            "autoplay, surface, device, app_ver, geo_country) VALUES "
            "('e-019', 'v000000077', 123, 'viewer-1', 1771039200000, 12, 60, false, 'foryou', 'ios', '1.10.2', 'vn'), "
            "('e-404', 'v000000404', 123, 'viewer-2', 1771042800000, 20, 30, false, 'foryou', 'ios', '1.10.2', 'vn')")
    execute("content_distribution",
            "INSERT INTO impression (impressionId, requestId, videoId, viewerId, surface, slot, servedAt, clicked, "
            "dwellMs, model, exp) VALUES ('imp-099', 'req-2', 'V000000099', 'viewer-3', 'FOR_YOU', 2, "
            "'2026-02-20 20:00:00', 0, 1500, '{\"name\": \"ranker\", \"version\": \"v1.3\"}', '{\"bucket\": \"B\"}')")
    execute("finance",
            "INSERT INTO creator_payout VALUES "
            "('2026-01', 'CR000123', 1200000, 0, 0, 120000, 1080000, '05/02/2026', 'PAID', 'BR-1', 'RUN-202601-001', "
            "'2026-02-05 10:00:00'), "
            "('2026-01', 'CR000205', 3000000, 0, 0, 300000, 2700000, '05/02/2026', 'PAID', 'BR-2', 'RUN-202601-001', "
            "'2026-02-05 10:00:00')")


def before_batch_c() -> None:
    execute("finance",
            "DELETE FROM creator_payout WHERE period = '2026-01' AND creator_code = 'CR000205'",
            "UPDATE creator_payout SET gross_amount = 1500000, pit_withheld = 150000, net_amount = 1350000, "
            "updated_at = '2026-03-10 09:00:00' WHERE period = '2026-01' AND creator_code = 'CR000123'")


def before_batch_d() -> None:
    execute("creator_crm", "UPDATE contract SET tier_name = 'Silver', updated_at = '2026-03-20 10:00:00' "
                           "WHERE contract_id = 'CT-150'")


def core_counts(client) -> dict:
    tables = client.query(
        "SELECT name, engine FROM system.tables WHERE database = currentDatabase() "
        "AND match(name, '^(dim|fact|map)_')").result_rows
    return {name: value(client, f"SELECT count() FROM {name}{' FINAL' if engine.startswith('Replacing') else ''}")
            for name, engine in tables}


def raw_total(client) -> int:
    tables = [r[0] for r in client.query(
        "SELECT name FROM system.tables WHERE database = currentDatabase() AND startsWith(name, 'raw_')").result_rows]
    return sum(value(client, f"SELECT count() FROM {name}") for name in tables)


def value(client, sql: str, **params):
    return client.query(sql, parameters=params or None).result_rows[0][0]


def reject(client, source_table: str, row_key: str):
    rows = client.query("SELECT rule_id, resolved FROM stg_rejected FINAL "
                        "WHERE source_table = {t:String} AND row_key = {k:String}",
                        parameters={"t": source_table, "k": row_key}).result_rows
    return rows[0] if rows else None


def load_sources(folder: Path) -> None:
    """Recreate the check_ source databases and fill them from <folder>/<database>.sql."""
    from app.db import statements
    from app.sources import SOURCES, reset_sources

    reset_sources(PREFIX)
    for _, database in SOURCES.values():
        execute(database, *statements((folder / f"{database}.sql").read_text(encoding="utf-8")))


def fresh_warehouse(database: str):
    """Recreate a ClickHouse database with the warehouse DDL and return a client on it."""
    from app.db import SCHEMA_DIR, statements, warehouse

    admin = warehouse(database=None)
    admin.command(f"DROP DATABASE IF EXISTS {database}")
    admin.command(f"CREATE DATABASE {database}")
    client = warehouse(database)
    for sql in statements((SCHEMA_DIR / "dw-schema-ddl.sql").read_text(encoding="utf-8")):
        client.command(sql)
    return client


@pytest.fixture(scope="module")
def ch():
    from app import etl
    from app.db import warehouse
    from app.sources import attach_sources

    load_sources(FIXTURES)
    admin = warehouse(database=None)
    client = fresh_warehouse(DATABASE)

    client.counts = {"A": etl.run(BATCH_A, client, PREFIX)}
    before_batch_b()
    client.counts["B"] = etl.run(BATCH_B, client, PREFIX)
    client.impression_reject_after_b = reject(client, "impression", "imp-099")
    before_batch_c()
    client.counts["C"] = etl.run(BATCH_C, client, PREFIX)

    client.before_rerun = (raw_total(client), core_counts(client))
    client.counts["C rerun"] = etl.run(BATCH_C, client, PREFIX)
    client.after_rerun = (raw_total(client), core_counts(client))
    before_batch_d()
    client.counts["D"] = etl.run(BATCH_D, client, PREFIX)
    yield client
    attach_sources(admin)


def test_slide_19_play_standardized(ch):
    row = ch.query("SELECT toString(event_at), watch_ms, creator_key FROM fact_play_event FINAL "
                   "WHERE play_id = 'e-019'").result_rows
    t2_key = value(ch, "SELECT creator_key FROM dim_creator FINAL WHERE creator_id = 'CR000123' AND tier = 'T2' "
                       "AND valid_from <= '2026-02-14' AND valid_to > '2026-02-14'")
    assert row == [("2026-02-14 03:20:00.000", 12000, t2_key)]
    assert ch.query("SELECT watch_sec, creator_id FROM raw_va_play_events WHERE event_id = 'e-019'").result_rows \
        == [(12, 123)]
    assert reject(ch, "play_events", "e-404") == ("NO_CREATOR", False)


def test_duplicate_play_kept_once(ch):
    assert value(ch, "SELECT count() FROM raw_va_play_events WHERE event_id = 'e-001'") == 2
    assert value(ch, "SELECT count() FROM fact_play_event FINAL WHERE play_id = 'e-001'") == 1


def test_slide_21_views_by_tier_on_the_day(ch):
    rows = ch.query("SELECT tier, sum(views) FROM fact_creator_category_daily JOIN dim_creator USING (creator_key) "
                    "WHERE category_id = 'ENT' AND date BETWEEN '2026-02-01' AND '2026-02-28' "
                    "GROUP BY tier ORDER BY tier").result_rows
    assert rows == [("T1", 3000), ("T2", 1200)]


def test_slide_22_creator_versions(ch):
    versions = ch.query("SELECT valid_from, valid_to, tier, segment FROM dim_creator FINAL "
                        "WHERE creator_id = 'CR000123' ORDER BY valid_from").result_rows
    assert versions == [
        (date(2025, 11, 1), date(2026, 1, 30), "T2", "NEW"),
        (date(2026, 1, 30), date(2026, 2, 15), "T2", "T2"),
        (date(2026, 2, 15), date(2100, 1, 1), "T1", "T1"),
    ]
    tier_on = "SELECT tier FROM dim_creator FINAL WHERE creator_id = 'CR000123' AND valid_from <= {d:Date} " \
              "AND {d:Date} < valid_to"
    assert value(ch, tier_on, d=date(2026, 2, 14)) == "T2"
    assert value(ch, tier_on, d=date(2026, 2, 16)) == "T1"
    assert value(ch, "SELECT countIf(valid_to <= valid_from) FROM dim_creator FINAL") == 0
    assert ch.query("SELECT DISTINCT countIf(is_current) FROM dim_creator FINAL GROUP BY creator_id").result_rows \
        == [(1,)]
    assert value(ch, "SELECT province_code FROM dim_creator FINAL WHERE creator_id = 'CR000123' AND is_current") \
        == "HN"


def test_change_before_graduation_then_graduation(ch):
    versions = ch.query("SELECT valid_from, valid_to, tier, segment FROM dim_creator FINAL "
                        "WHERE creator_id = 'CR000150' ORDER BY valid_from").result_rows
    assert versions == [
        (date(2026, 1, 20), date(2026, 3, 20), "T3", "NEW"),
        (date(2026, 3, 20), date(2026, 4, 20), "T2", "NEW"),
        (date(2026, 4, 20), date(2100, 1, 1), "T2", "T2"),
    ]


def test_codes_and_calendar_standardized(ch):
    assert ch.query("SELECT creator_id, gender, birth_year FROM dim_creator_pii FINAL ORDER BY creator_id").result_rows \
        == [("CR000123", "FEMALE", 1998), ("CR000150", "FEMALE", 2001), ("CR000205", "MALE", None)]
    assert ch.query("SELECT video_id, category_id FROM dim_video FINAL ORDER BY video_id").result_rows == [
        ("v000000077", "ENT"), ("v000000099", "ENT"), ("v000000150", "EDU"), ("v000000205", "ENT")]
    assert value(ch, "SELECT groupArray(day_of_month) FROM dim_date WHERE is_tet_period") == [16, 17, 18, 19, 20]
    assert value(ch, "SELECT is_tet_month FROM dim_month WHERE month_key = 202602")


def test_rejected_impression_retried_when_video_arrives(ch):
    assert ch.impression_reject_after_b == ("NO_CREATOR", False)
    assert value(ch, "SELECT count() FROM fact_impression_event FINAL WHERE impression_id = 'imp-099'") == 1
    assert reject(ch, "impression", "imp-099") == ("NO_CREATOR", True)


def test_finance_month_swapped_as_one_piece(ch):
    rows = ch.query("SELECT d.creator_id, toString(f.net_paid_vnd) FROM fact_finance_payout_month AS f "
                    "JOIN dim_creator AS d USING (creator_key) WHERE f.month_key = 202601").result_rows
    assert rows == [("CR000123", "1350000")]


def test_layers_reconcile_for_daily_stats(ch):
    for batch in ["A", "B", "C"]:
        n = ch.counts[batch]["video_daily_stats"]
        assert n["raw"] == n["core"] + n["rejected"], batch
    assert ch.counts["A"]["video_daily_stats"]["raw"] == 3
    assert ch.counts["B"]["video_daily_stats"]["raw"] == 4


def test_rerun_changes_nothing(ch):
    assert ch.after_rerun == ch.before_rerun
    assert all(n["raw"] == 0 for n in ch.counts["C rerun"].values())
