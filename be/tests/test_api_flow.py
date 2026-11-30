"""The monthly cycle through the API on the open month of a small bootstrap (300 creators, January and February
replayed, March open): plan, simulate, ETL, snapshot, runs, approval rules, Finance pay, rerun, goal-seek.

Needs running ClickHouse, PostgreSQL and MySQL; skipped unless DSS_INTEGRATION=1. Resets the demo databases.
"""
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(os.environ.get("DSS_INTEGRATION") != "1", reason="needs running databases")

ANALYST, APPROVER, FINANCE = ({"X-User": u} for u in ("analyst", "approver", "finance"))
MONTH = 202603
POLICY_FIELDS = {"fund_vnd", "reserve_ratio", "floor_ratio", "min_videos", "category_rules", "rpm_min_vnd",
                 "bonus_max_ratio", "cr_low_ratio", "cr_high_ratio", "topup_tolerance", "psi_t1", "psi_t2", "psi_t3",
                 "upper_band_t1", "upper_band_t2", "upper_band_t3", "min_share_t1", "min_share_t2",
                 "min_share_t3", "d_min"}


@pytest.fixture(scope="module")
def api():
    subprocess.run([sys.executable, "-m", "app.bootstrap", "--creators", "300", "--months", "3", "--history", "2"],
                   check=True)
    from app.main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def policy(api):
    return api.get(f"/api/policies?month={MONTH}").json()[-1]


def decide(api, kind: str, object_id: str, action: str, user: dict) -> int:
    return api.post(f"/api/decisions/{kind}/{object_id}/{action}", json={}, headers=user).status_code


def test_months_after_bootstrap(api):
    flags = {m["month_key"]: m for m in api.get("/api/months").json()}
    assert flags[202602]["paid"] and flags[202602]["loaded"]
    assert not flags[MONTH]["simulated"] and not flags[MONTH]["payout_approved"]


def test_quality_rules_are_set_by_business_roles(api):
    limits = {"unmapped_max_share": 0.03, "reserve_max_ratio": 0.10, "fund_change_max_ratio": 0.35,
              "pending_max_share": 0.10}
    assert api.post("/api/dq-rules", json=limits, headers=ANALYST).status_code == 403
    saved = api.post("/api/dq-rules", json=limits, headers=FINANCE)
    assert saved.status_code == 200
    assert api.get("/api/dq-rules").json()[0]["version"] == saved.json()["version"]


def test_policy_accepts_priority_rules_between_any_categories(api, policy):
    body = {k: v for k, v in policy.items() if k in POLICY_FIELDS} | {"month_key": MONTH}
    bad = body | {"category_rules": [{"category": "EDU", "reference": "EDU", "ratio": 1.2}]}
    assert api.post("/api/policies", json=bad, headers=ANALYST).status_code == 422
    good = body | {"category_rules": [{"category": "TECH", "reference": "ENT", "ratio": 1.1}]}
    assert api.post("/api/policies", json=good, headers=ANALYST).status_code == 200


def test_monthly_cycle(api, policy):
    ref = {"month_key": MONTH, "policy_id": policy["policy_id"], "policy_version": policy["version"]}
    plan = api.post("/api/exposure/plans", headers=ANALYST, json=ref).json()
    assert plan["solver_status"] == "OPTIMAL"
    assert decide(api, "plans", plan["plan_id"], "submit", ANALYST) == 200
    assert decide(api, "plans", plan["plan_id"], "approve", FINANCE) == 403
    assert decide(api, "plans", plan["plan_id"], "approve", APPROVER) == 200

    assert api.post(f"/api/world/{MONTH}/simulate", headers=ANALYST).status_code == 200
    assert api.post(f"/api/world/{MONTH}/simulate", headers=ANALYST).status_code == 409
    assert api.post(f"/api/etl/{MONTH}", headers=ANALYST).status_code == 200
    assert api.get(f"/api/etl/{MONTH}/layers").json()["batches"]

    snapshot = api.post("/api/snapshots", json={"month_key": MONTH}, headers=ANALYST).json()
    assert snapshot["dq_passed"] is True
    assert snapshot["dq_rule_version"] == api.get("/api/dq-rules").json()[0]["version"]
    runs = api.post("/api/runs", headers=ANALYST, json={"snapshot_id": snapshot["snapshot_id"],
                                                        "policy_id": policy["policy_id"],
                                                        "policy_version": policy["version"]}).json()["run_ids"]
    assert len(runs) == 3
    dss_run, second = runs[0], runs[1]

    kpis = {(k["run_id"], k["kpi_name"]): k["value"] for k in api.get(f"/api/months/{MONTH}/compare").json()["kpis"]}
    assert kpis[(dss_run, "budget_accuracy")] == pytest.approx(1.0, abs=1e-11)   # to the VND
    assert kpis[(dss_run, "floor_violations")] == 0
    assert kpis[(dss_run, "category_rules_broken")] == 0

    top = api.get(f"/api/runs/{dss_run}/creators?limit=1").json()[0]
    assert api.get(f"/api/runs/{dss_run}/creators/{top['creator_id']}").json()
    floor = api.post(f"/api/runs/{dss_run}/seek-floor", json={"max_topup_vnd": 1e12}).json()
    assert floor["floor_ratio"] == pytest.approx(1.0, abs=1e-3)
    fund = api.post(f"/api/runs/{dss_run}/seek-fund", json={"max_rate_cut": 1.0}).json()
    assert fund["budget_vnd"] <= fund["current_budget_vnd"] + 1

    assert decide(api, "runs", dss_run, "approve", APPROVER) == 409    # still a draft
    assert decide(api, "runs", dss_run, "submit", ANALYST) == 200
    assert decide(api, "runs", dss_run, "approve", FINANCE) == 403
    assert decide(api, "runs", dss_run, "approve", APPROVER) == 200
    assert decide(api, "runs", second, "submit", ANALYST) == 200
    assert decide(api, "runs", second, "approve", APPROVER) == 409     # one approved run per month

    assert api.post(f"/api/runs/{dss_run}/pay", headers=ANALYST).status_code == 403
    paid = api.post(f"/api/runs/{dss_run}/pay", headers=FINANCE).json()
    assert paid["status"] == "PAID" and paid["payslips"] > 0
    registry = {r["run_id"]: r for r in api.get(f"/api/runs?month={MONTH}").json()}
    assert registry[dss_run]["status"] == "PAID" and registry[dss_run]["paid_by"] == "finance"

    from app.db import source_mysql
    with source_mysql("finance") as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*), min(dss_run_ref) FROM creator_payout WHERE period = '2026-03'")
        assert cur.fetchone() == (paid["payslips"], dss_run)

    assert api.post(f"/api/runs/{dss_run}/rerun").json()["matches"] is True
    assert api.get(f"/api/runs/{dss_run}/export").status_code == 200
    assert len(api.get(f"/api/exposure/{MONTH}/review").json()) == 4


def test_model_management(api, policy):
    ref = {"month_key": MONTH, "policy_id": policy["policy_id"], "policy_version": policy["version"]}
    sweep = api.post("/api/exposure/sweep", json=ref | {"s_new_values": [0.05, 0.1, 0.99], "psi_values": [None]}).json()
    assert [row["feasible"] for row in sweep] == [True, True, False]
    sensitivity = api.post("/api/exposure/budget-sweep", json=ref | {"s_new": 0.1, "factors": [0.9, 1.0, 1.1]}).json()
    assert [row["factor"] for row in sensitivity] == [0.9, 1.0, 1.1]
    assert {m["name"] for m in api.get("/api/models").json()} == {"Pay LP", "B1 keep rates", "B2 uniform scaling", "Plan LP"}


def test_analytics(api):
    for item in api.get("/api/analytics").json():
        assert api.get(f"/api/analytics/{item['name']}?month={MONTH}").status_code == 200
