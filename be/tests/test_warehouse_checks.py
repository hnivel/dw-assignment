"""Warehouse queries (dw-schema.md section 5) on hand-checked source rows (fixtures/warehouse/<database>.sql) loaded
through the real ETL.

CR000001 reproduces the worked example of the payout model: net views 1,985,000; 900 views held at the 1 Sep payout
and released from August (slide 23); audit adjustment -5,808 VND. CR000003 is promoted on 15 Feb (slide 22).
Batches: 3 Feb, 3 Mar (February), 3 Sep (August), 3 Oct (September), 6 Oct (a late view correction).
Needs running ClickHouse, PostgreSQL and MySQL; skipped unless DSS_INTEGRATION=1. Uses the ClickHouse database
dw_check and the check_ source databases; dw, dss and the demo sources are untouched.
"""
import os
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from test_etl import PREFIX, execute, fresh_warehouse, load_sources

pytestmark = pytest.mark.skipif(os.environ.get("DSS_INTEGRATION") != "1", reason="needs running databases")

DATABASE = "dw_check"
FIXTURES = Path(__file__).parent / "fixtures" / "warehouse"
POLICY = {"bonus_max": 0.2, "cr_low": 0.3, "cr_high": 0.7, "min_videos": 8, "floor_ratio": 0.9}
GATE = {"unmapped_max": 0.02, "reserve_max": 0.10, "fund_change_max": 0.30, "pending_max": 0.10}

FEB = POLICY | {
    "month_start": date(2026, 2, 1), "month_end": date(2026, 2, 28), "tau": datetime(2026, 3, 3, 12, tzinfo=timezone.utc),
    "snapshot_id": "SNAP-202602-01", "prev_month_key": 202601, "prev_run_id": "",
}
AUG = {
    "month_start": date(2026, 8, 1), "month_end": date(2026, 8, 31), "tau": datetime(2026, 9, 3, 12, tzinfo=timezone.utc),
    "snapshot_id": "SNAP-202608-01", "prev_month_key": 202607, "prev_run_id": "", "run_id": "RUN-202608-001",
    "month_key": 202608, "rpm_vnd": 10_000.0, "edu_rpm_vnd": 12_100.0, "bonus": 0.2,
}
SEP = POLICY | GATE | {
    "month_start": date(2026, 9, 1), "month_end": date(2026, 9, 30), "tau": datetime(2026, 10, 1, 3, tzinfo=timezone.utc),
    "snapshot_id": "SNAP-202609-01", "prev_month_key": 202608, "prev_run_id": "RUN-202608-001",
    "run_id": "RUN-202609-001", "month_key": 202609, "rpm_vnd": 9_000.0, "edu_rpm_vnd": 10_800.0, "bonus": 0.0,
    "creator_id": "CR000001", "quarter_start": date(2026, 7, 1), "quarter_end": date(2026, 9, 30), "n_min": 8,
    "psi": 0.8, "baseline_month_key": 202608, "cohort_start": date(2026, 8, 1), "cohort_end": date(2026, 8, 31),
    "min_income_vnd": 1_000_000, "run_ids": ["RUN-202609-001"], "plan_id": "EXP-202609-01",
    "plan_ids": ["EXP-202609-01"], "distributable_vnd": 4_800_000_000.0,
    "rule_category": ["EDU"], "rule_reference": ["GENERAL"], "rule_ratio": [1.2],
}
OCT_BUDGET = GATE | {"month_start": date(2026, 10, 1), "month_end": date(2026, 10, 31),
                     "snapshot_id": "SNAP-202610-BUDGET"}
OCT_LOOSE = OCT_BUDGET | {"snapshot_id": "SNAP-202610-LOOSE", "fund_change_max": 0.50, "pending_max": 0.05}

PLAN_SEGMENTS = """
INSERT INTO dss_exposure_plan_segment VALUES
    ('EXP-202609-01', 'NEW', 0.1, 3, 2, 0.15, 0.5, false, false, 450000, 200000, 300000, 0, false),
    ('EXP-202609-01', 'T1', 6.0, 6, 5, 6.0, 0, false, false, 36000000, 30000000, 30000000, 0, false),
    ('EXP-202609-01', 'T2', 0.07, 5, 4, 0.063, -0.1, true, false, 315000, 280000, 252000, 0, false),
    ('EXP-202609-01', 'T3', 0.17, 4, 3, 0.153, -0.1, true, false, 612000, 510000, 459000, 0, false)
"""


def at(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def stub_run(client, params: dict) -> None:
    from app.db import _used, statements

    for sql in statements((FIXTURES / "stub_run.sql").read_text(encoding="utf-8")):
        client.command(sql, parameters=_used(sql, params))


@pytest.fixture(scope="module")
def ch():
    from app import etl
    from app.db import run_query, warehouse
    from app.sources import attach_sources

    load_sources(FIXTURES)
    admin = warehouse(database=None)
    client = fresh_warehouse(DATABASE)

    etl.run(at(2026, 2, 3, 12), client, PREFIX)
    execute("creator_crm", "UPDATE contract SET tier_name = 'Gold', updated_at = '2026-02-15 10:00:00' "
                           "WHERE contract_id = 'CT-3'")
    etl.run(at(2026, 3, 3, 12), client, PREFIX)
    run_query(client, "Q1", FEB)
    run_query(client, "Q2", FEB)
    client.feb_inputs = run_query(client, "Q3", FEB)[0]

    etl.run(at(2026, 9, 3, 12), client, PREFIX)
    run_query(client, "Q1", AUG)
    run_query(client, "Q2", AUG)
    stub_run(client, AUG)
    run_query(client, "ledger", AUG)

    execute("creator_crm", "UPDATE contract SET tier_name = 'Gold', updated_at = '2026-09-15 10:00:00' "
                           "WHERE contract_id = 'CT-2'")
    etl.run(at(2026, 10, 3, 12), client, PREFIX)
    run_query(client, "Q1", SEP)
    run_query(client, "Q2", SEP)
    run_query(warehouse(DATABASE, join_use_nulls=1), "Q1", SEP | {"snapshot_id": "SNAP-NULLS"})
    client.q8_before = run_query(client, "Q8", SEP)[0]
    execute("video_analytics", "UPDATE video_daily_stats SET views_total = 6000, views_5s = 5000, "
                               "updated_at = '2026-10-05 01:00:00+00' "
                               "WHERE video_id = 'v000000012' AND stat_date = '2026-08-29'")
    etl.run(at(2026, 10, 6, 12), client, PREFIX)
    client.q8_after = run_query(client, "Q8", SEP)[0]

    stub_run(client, SEP)
    client.command(PLAN_SEGMENTS)
    run_query(client, "Q12", AUG)
    run_query(client, "Q12", SEP)
    client.results = {name: run_query(client, name, SEP)
                      for name in ["Q3", "Q4", "Q5", "Q6", "Q7", "Q9", "Q10", "Q11", "Q13", "Q14", "Q15",
                                   "X1", "X2", "X3", "X4", "X5", "X6"]}
    run_query(client, "Q9", OCT_BUDGET)
    run_query(client, "Q9", OCT_LOOSE)
    yield client
    attach_sources(admin)
    admin.command(f"DROP DATABASE IF EXISTS {DATABASE}")


def value(ch, sql, **params):
    return ch.query(sql, parameters=params or None).result_rows[0][0]


def mart(ch, column, category, snapshot_id="SNAP-202609-01"):
    return value(ch, f"SELECT {column} FROM mart_creator_category_month FINAL WHERE snapshot_id = {{s:String}} "
                     "AND creator_id = 'CR000001' AND category_code = {c:String}", s=snapshot_id, c=category)


def creator_month(ch, column, creator_id, snapshot_id="SNAP-202609-01"):
    return value(ch, f"SELECT {column} FROM mart_creator_month FINAL WHERE snapshot_id = {{s:String}} "
                     "AND creator_id = {c:String}", s=snapshot_id, c=creator_id)


def dq(ch, check_id, snapshot_id="SNAP-202609-01"):
    return value(ch, "SELECT status FROM mart_dq_result WHERE snapshot_id = {s:String} AND check_id = {c:String}",
                 s=snapshot_id, c=check_id)


def adjustments(rows):
    return {r["creator_id"]: r["audit_adjustment_vnd"] for r in rows}


def test_worked_example_net_views(ch):
    assert mart(ch, "net_qviews", "ENT") == 1_985_000


def test_slide_23_views_held_at_september_payout_then_released(ch):
    assert mart(ch, "held_qviews", "EDU", "SNAP-202608-01") == 900
    assert value(ch, "SELECT settlement_type FROM dss_settlement_ledger WHERE creator_id = 'CR000001' "
                     "AND traffic_date = '2026-08-30'") == "HELD"
    assert mart(ch, "released_qviews", "EDU") == 900


def test_tier_at_month_start_uses_version_valid_on_day_one(ch):
    assert creator_month(ch, "tier_at_start", "CR000002") == "T3"


def test_slide_22_february_tier_at_start_and_not_protected(ch):
    assert creator_month(ch, "tier_at_start", "CR000003", "SNAP-202602-01") == "T2"
    assert creator_month(ch, "videos_published", "CR000003", "SNAP-202602-01") >= 8
    assert creator_month(ch, "payout_prev_vnd", "CR000003", "SNAP-202602-01") > 0
    assert creator_month(ch, "payout_avg3_vnd", "CR000003", "SNAP-202602-01") > 0
    rows = [r for r in ch.feb_inputs if r["creator_id"] == "CR000003"]
    assert rows and all(r["is_eligible"] and not r["is_protected"] for r in rows)


def test_suspended_creator(ch):
    assert creator_month(ch, "is_suspended", "CR000150") is True


def test_audit_adjustment_of_worked_example(ch):
    assert adjustments(ch.q8_before)["CR000001"] == -5808


def test_audit_adjustment_ignores_late_view_corrections(ch):
    assert value(ch, "SELECT sum(views) FROM fact_video_daily FINAL WHERE video_id = 'v000000012' "
                     "AND date = '2026-08-29'") == 6000
    assert adjustments(ch.q8_after)["CR000001"] == -5808


def test_snapshot_freezes_the_audit_adjustment(ch):
    assert creator_month(ch, "audit_adjustment_vnd", "CR000001") == adjustments(ch.q8_before)["CR000001"]
    assert adjustments(ch.results["Q3"][2])["CR000001"] == -5808


def test_kpis_one_row_each(ch):
    assert value(ch, "SELECT count() FROM dss_kpi_result WHERE object_id = 'RUN-202609-001'") == 11


def test_segment_baseline_has_four_segments(ch):
    assert value(ch, "SELECT count() FROM mart_segment_month FINAL WHERE month_key = 202608") == 4


def test_plan_inputs_in_slide_units(ch):
    rows = ch.results["Q13"][0]
    assert [r["segment_code"] for r in rows] == ["NEW", "T1", "T2", "T3"]
    assert all(r["total_impressions_m"] == 10 for r in rows)


def test_plan_vs_actual_reports_delivered_traffic(ch):
    rows = ch.results["Q14"][0]
    assert len(rows) == 4 and all(r["delivered_m"] > 0 for r in rows)
    assert all(r["forecast_topup_vnd"] == 0 and r["actual_topup_vnd"] is not None for r in rows)


def test_review_insights_have_plain_columns_and_values(ch):
    cohort, provinces, freshness = (ch.results[name][0] for name in ("Q15", "X5", "X6"))
    assert cohort and "creator_id" in cohort[0]
    assert provinces and all(r["province_name"] for r in provinces)
    assert {r["source"] for r in freshness} == {"play_events", "impressions", "fraud_audits"}
    assert all(r["p95_delay_hours"] is not None for r in freshness)


def test_no_impression_without_creator_in_core(ch):
    assert value(ch, "SELECT count() FROM fact_impression_event FINAL WHERE creator_key = 0") == 0


@pytest.mark.parametrize("check_id, status", [
    ("DQ_NO_CREATOR", "WARN"), ("DQ_LAYERS", "PASS"), ("DQ_UNMAPPED", "PASS"), ("DQ_BUDGET", "PASS"),
    ("DQ_PENDING", "PASS"), ("DQ_RUN_DUPLICATE", "PASS"),
])
def test_data_quality_checks(ch, check_id, status):
    assert dq(ch, check_id) == status


def test_gate_writes_exactly_six_checks(ch):
    assert value(ch, "SELECT count() FROM mart_dq_result WHERE snapshot_id = 'SNAP-202609-01'") == 6


def test_budget_check_fails_when_fund_changes_over_30_percent(ch):
    assert dq(ch, "DQ_BUDGET", "SNAP-202610-BUDGET") == "FAIL"


def test_budget_check_uses_the_business_limit(ch):
    assert dq(ch, "DQ_BUDGET", "SNAP-202610-LOOSE") == "PASS"


def test_gate_stores_the_business_thresholds(ch):
    thresholds = dict(ch.query("SELECT check_id, threshold FROM mart_dq_result "
                               "WHERE snapshot_id = 'SNAP-202610-LOOSE'").result_rows)
    assert thresholds["DQ_PENDING"] == pytest.approx(0.05)
    assert thresholds["DQ_UNMAPPED"] == pytest.approx(0.02)


def test_kpi_counts_broken_category_rules(ch):
    assert value(ch, "SELECT value FROM dss_kpi_result WHERE object_id = 'RUN-202609-001' "
                     "AND kpi_name = 'category_rules_broken'") == 0


def test_held_views_do_not_depend_on_join_use_nulls(ch):
    held = dict(ch.query("SELECT snapshot_id, sum(held_qviews) FROM mart_creator_category_month FINAL "
                         "WHERE month_key = 202609 GROUP BY snapshot_id").result_rows)
    assert held["SNAP-NULLS"] == held["SNAP-202609-01"] > 0


def test_same_time_audit_revisions_highest_revision_wins(ch):
    assert creator_month(ch, "flagged_days", "CR000004") == 1


def test_finance_table_partitioned_by_month(ch):
    assert value(ch, f"SELECT partition_key FROM system.tables WHERE database = '{DATABASE}' "
                     "AND name = 'fact_finance_payout_month'") == "month_key"


def test_personal_data_only_in_pii_table(ch):
    assert value(ch, f"SELECT count() FROM system.columns WHERE database = '{DATABASE}' AND table = 'dim_creator' "
                     "AND name IN ('display_name', 'gender', 'birth_year')") == 0
