"""World simulator (app.world) end to end: seed 300 creators, simulate January and February 2026, load January
through the ETL. Checks that the ETL accepts the rows, the NEW share of impressions, determinism, the response to
a plan and the Tết surge.
Needs running ClickHouse, PostgreSQL and MySQL; skipped unless DSS_INTEGRATION=1. Uses the source databases
world_<database> and world_b_<database> and the ClickHouse database dw_world_check; dw, dss and the demo sources
are untouched.
"""
import os
from datetime import date

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("DSS_INTEGRATION") != "1", reason="needs running databases")

DATABASE = "dw_world_check"
PREFIX, OTHER_PREFIX = "world_", "world_b_"
CREATORS, START = 300, date(2026, 1, 1)


def source_totals(prefix: str) -> dict:
    from app.db import source_mysql, source_pg

    totals = {}
    with source_pg(prefix + "video_analytics") as conn, conn.cursor() as cur:
        for table in ["video_catalog", "video_daily_stats", "play_events"]:
            totals[table] = cur.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
        totals["views"] = cur.execute("SELECT sum(views_total) AS n FROM video_daily_stats").fetchone()["n"]
    with source_pg(prefix + "trust_safety") as conn, conn.cursor() as cur:
        totals["AuditResults"] = cur.execute('SELECT count(*) AS n FROM "AuditResults"').fetchone()["n"]
    with source_mysql(prefix + "content_distribution") as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*), sum(impressions) FROM impression_daily")
        totals["impression_daily"], totals["impressions"] = cur.fetchone()
    with source_mysql(prefix + "creator_crm") as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*), sum(tier_name = 'Gold') FROM contract")
        totals["contract"], totals["gold"] = cur.fetchone()
    return totals


@pytest.fixture(scope="module")
def world():
    from app import etl, world as simulator
    from app.db import SCHEMA_DIR, statements, warehouse
    from app.months import default_tau
    from app.sources import attach_sources

    simulator.seed(CREATORS, START, months=3, prefix=PREFIX)
    january = simulator.simulate_month(202601, prefix=PREFIX)
    simulator.seed(CREATORS, START, months=3, prefix=OTHER_PREFIX)
    simulator.simulate_month(202601, prefix=OTHER_PREFIX)
    totals = (source_totals(PREFIX), source_totals(OTHER_PREFIX))

    admin = warehouse(database=None)
    admin.command(f"DROP DATABASE IF EXISTS {DATABASE}")
    admin.command(f"CREATE DATABASE {DATABASE}")
    ch = warehouse(DATABASE)
    for sql in statements((SCHEMA_DIR / "dw-schema-ddl.sql").read_text(encoding="utf-8")):
        ch.command(sql)
    etl.run(default_tau(202601), ch, PREFIX)
    crm_creators = totals[0]["contract"]

    without_plan = simulator.simulate_month(202602, prefix=OTHER_PREFIX)
    organic = without_plan["organic_impressions"]
    plan = organic | {"NEW": 2 * organic["NEW"]}
    with_plan = simulator.simulate_month(202602, plan=plan, prefix=PREFIX)
    yield {"ch": ch, "crm_creators": crm_creators, "january": january, "totals": totals,
           "without_plan": without_plan, "with_plan": with_plan}
    attach_sources(admin)


def value(ch, sql: str):
    return ch.query(sql).result_rows[0][0]


def test_january_loads_through_the_etl(world):
    ch = world["ch"]
    assert value(ch, "SELECT uniqExact(creator_id) FROM dim_creator FINAL") == world["crm_creators"]
    assert value(ch, "SELECT count() FROM fact_video_daily FINAL WHERE toYYYYMM(date) = 202601") > 0
    assert value(ch, "SELECT count() FROM fact_fraud_audit_version WHERE toYYYYMM(traffic_date) = 202601") > 0
    new_share = value(ch, "SELECT sumIf(f.impressions, d.segment = 'NEW') / sum(f.impressions) "
                          "FROM fact_creator_category_daily AS f FINAL "
                          "JOIN (SELECT creator_key, segment FROM dim_creator FINAL) AS d USING (creator_key) "
                          "WHERE toYYYYMM(f.date) = 202601")
    assert 0.04 <= new_share <= 0.12
    assert value(ch, "SELECT count() FROM stg_rejected FINAL WHERE source_table = 'video_daily_stats' "
                     "AND rule_id = 'NO_CREATOR' AND NOT resolved") <= 5


def test_new_creators_split_into_month_start_and_joiners(world):
    january = world["january"]
    assert 0 < january["joined"] < january["creators"]["NEW"]


def test_deterministic(world):
    first, second = world["totals"]
    assert first == second


def test_plan_doubles_new_impressions_with_saturating_views(world):
    planned, organic = world["with_plan"], world["without_plan"]
    assert planned["organic_impressions"] == organic["organic_impressions"]
    assert planned["impressions"]["NEW"] / organic["impressions"]["NEW"] == pytest.approx(2, rel=0.01)
    assert planned["views"]["NEW"] / organic["views"]["NEW"] == pytest.approx(2 ** 0.6, rel=0.01)
    assert planned["views"]["T1"] == pytest.approx(organic["views"]["T1"], rel=0.001)


def test_tet_surge_lifts_entertainment_views(world):
    from app.db import source_pg

    with source_pg(OTHER_PREFIX + "video_analytics") as conn, conn.cursor() as cur:
        cur.execute("SELECT avg(s.views_total) FILTER (WHERE s.stat_date BETWEEN '2026-02-10' AND '2026-02-25') AS tet, "
                    "avg(s.views_total) FILTER (WHERE s.stat_date BETWEEN '2026-02-01' AND '2026-02-09') AS early "
                    "FROM video_daily_stats AS s JOIN video_catalog AS v USING (video_id) "
                    "WHERE lower(trim(v.category_id)) = 'ent'")
        row = cur.fetchone()
    assert float(row["tet"]) > 1.4 * float(row["early"])
