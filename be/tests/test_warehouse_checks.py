"""Warehouse queries on a small hand-checked dataset (fixtures/warehouse_sample.sql), in a separate database.

CR000001 reproduces the worked example of the payout model: net views 1,985,000, 900 views released from August,
audit adjustment -5,808 VND. Other checks cover the fixes of dw-schema.md 1.1. Needs a running ClickHouse;
skipped unless DSS_INTEGRATION=1. The demo database is not touched.
"""
import os
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("DSS_INTEGRATION") != "1", reason="needs a running ClickHouse")

DATABASE = "dw_check"
FIXTURES = Path(__file__).parent / "fixtures"

SEP = {
    "month_start": date(2026, 9, 1), "month_end": date(2026, 9, 30), "month_key": 202609, "prev_month_key": 202608,
    "tau": datetime(2026, 10, 1, 3, tzinfo=timezone.utc), "snapshot_id": "SNAP-202609-01", "run_id": "RUN-202609-001",
    "creator_id": "CR000001", "quarter_start": date(2026, 7, 1), "quarter_end": date(2026, 9, 30), "n_min": 8,
    "tenure_days": 90, "psi": 0.8, "baseline_month_key": 202608, "cohort_start": date(2026, 8, 1),
    "cohort_end": date(2026, 8, 31), "min_income_vnd": 1_000_000, "prev_run_id": "RUN-202608-001",
    "run_ids": ["RUN-202609-001"], "plan_id": "EXP-202609-01", "plan_ids": ["EXP-202609-01"],
    "distributable_vnd": 4_800_000_000.0, "bonus_max": 0.2, "cr_low": 0.3, "cr_high": 0.7, "min_videos": 8,
    "floor_ratio": 0.9,
}
AUG = SEP | {"month_start": date(2026, 8, 1), "month_end": date(2026, 8, 31), "run_id": "RUN-202608-001"}


@pytest.fixture(scope="module")
def ch():
    from app.db import SCHEMA_DIR, run_query, statements, warehouse

    admin = warehouse(database=None)
    admin.command(f"DROP DATABASE IF EXISTS {DATABASE}")
    admin.command(f"CREATE DATABASE {DATABASE}")
    client = warehouse(DATABASE)
    for sql in statements((SCHEMA_DIR / "dw-schema-ddl.sql").read_text(encoding="utf-8")):
        client.command(sql)
    for sql in statements((FIXTURES / "warehouse_sample.sql").read_text(encoding="utf-8")):
        client.command(sql)

    run_query(client, "Q1", SEP)
    run_query(client, "Q2", SEP)
    run_query(warehouse(DATABASE, join_use_nulls=1), "Q1", SEP | {"snapshot_id": "SNAP-NULLS"})
    client.q8_before = run_query(client, "Q8", SEP)[0]
    # A late correction of the views of a day that was already paid.
    client.command("INSERT INTO fact_creator_category_daily VALUES ('2026-08-30', 'CR000001', 'EDU', 1, 6000, 5000, "
                   "3000, 0, 0, 0, 0, 0, 0, 0, 0, 0, 'late-correction', now64(3), 2)")
    client.q8_after = run_query(client, "Q8", SEP)[0]

    for sql in statements((FIXTURES / "stub_run.sql").read_text(encoding="utf-8")):
        client.command(sql)
    run_query(client, "Q12", AUG)
    run_query(client, "Q12", SEP)
    client.results = {name: run_query(client, name, SEP)
                      for name in ["Q3", "Q4", "Q5", "Q6", "Q7", "Q9", "Q10", "Q11", "Q13", "Q14", "Q15",
                                   "X1", "X2", "X3", "X4", "X5", "X6"]}
    yield client
    admin.command(f"DROP DATABASE IF EXISTS {DATABASE}")


def value(ch, sql):
    return ch.query(sql).result_rows[0][0]


def mart(ch, column, category):
    return value(ch, f"SELECT {column} FROM mart_creator_category_month FINAL WHERE snapshot_id = 'SNAP-202609-01' "
                     f"AND creator_id = 'CR000001' AND category_code = '{category}'")


def dq(ch, check_id):
    return value(ch, f"SELECT status FROM mart_dq_result WHERE check_id = '{check_id}'")


def test_worked_example_net_views(ch):
    assert mart(ch, "net_qviews", "ENT") == 1_985_000


def test_held_views_released_from_previous_month(ch):
    assert mart(ch, "released_qviews", "EDU") == 900


def test_tier_at_month_start_uses_version_valid_on_day_one(ch):
    assert value(ch, "SELECT tier_at_start FROM mart_creator_month FINAL WHERE creator_id = 'CR000002'") == "T3"


def test_suspended_creator(ch):
    assert value(ch, "SELECT is_suspended FROM mart_creator_month FINAL WHERE creator_id = 'CR000150'") is True


def test_audit_adjustment_of_worked_example(ch):
    assert {r["creator_id"]: r["audit_adjustment_vnd"] for r in ch.q8_before}["CR000001"] == -5808


def test_audit_adjustment_ignores_late_view_corrections(ch):
    assert {r["creator_id"]: r["audit_adjustment_vnd"] for r in ch.q8_after}["CR000001"] == -5808


def test_kpis_one_row_each(ch):
    assert value(ch, "SELECT count() FROM dss_kpi_result WHERE object_id = 'RUN-202609-001'") == 7


def test_segment_baseline_has_four_segments(ch):
    assert value(ch, "SELECT count() FROM mart_segment_month FINAL WHERE month_key = 202608 "
                     "AND tenure_threshold_days = 90") == 4


def test_plan_vs_actual_reports_delivered_traffic(ch):
    rows = ch.results["Q14"][0]
    assert len(rows) == 4 and all(r["delivered_k"] > 0 for r in rows)


def test_no_impression_without_creator_in_core(ch):
    assert value(ch, "SELECT count() FROM fact_impression_event WHERE creator_id = ''") == 0


@pytest.mark.parametrize("check_id, status", [
    ("DQ_NO_CREATOR", "WARN"), ("DQ_VIEW_IDENTITY", "PASS"), ("DQ_UNMAPPED", "PASS"), ("DQ_RUN_DUPLICATE", "PASS"),
])
def test_data_quality_checks(ch, check_id, status):
    assert dq(ch, check_id) == status


def test_held_views_do_not_depend_on_join_use_nulls(ch):
    held = dict(ch.query("SELECT snapshot_id, sum(held_qviews) FROM mart_creator_category_month FINAL "
                         "GROUP BY snapshot_id").result_rows)
    assert held["SNAP-NULLS"] == held["SNAP-202609-01"] > 0


def test_same_time_audit_revisions_highest_revision_wins(ch):
    assert value(ch, "SELECT flagged_days FROM mart_creator_month FINAL WHERE creator_id = 'CR000004'") == 1


def test_finance_table_partitioned_by_month(ch):
    assert value(ch, f"SELECT partition_key FROM system.tables WHERE database = '{DATABASE}' "
                     "AND name = 'fact_finance_payout_month'") == "month_key"


def test_personal_data_only_in_pii_table(ch):
    assert value(ch, f"SELECT count() FROM system.columns WHERE database = '{DATABASE}' AND table = 'dim_creator' "
                     "AND name IN ('display_name', 'gender', 'birth_year')") == 0
