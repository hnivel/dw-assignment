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
    runs = api.post("/api/runs", headers=ANALYST, json={"snapshot_id": snapshot["snapshot_id"],
                                                        "policy_id": policy["policy_id"],
                                                        "policy_version": policy["version"]}).json()["run_ids"]
    assert len(runs) == 3
    dss_run, second = runs[0], runs[1]

    kpis = {(k["run_id"], k["kpi_name"]): k["value"] for k in api.get(f"/api/months/{MONTH}/compare").json()["kpis"]}
    assert kpis[(dss_run, "budget_accuracy")] == pytest.approx(1.0, abs=1e-11)   # to the VND
    assert kpis[(dss_run, "floor_violations")] == 0

    top = api.get(f"/api/runs/{dss_run}/creators?limit=1").json()[0]
    assert api.get(f"/api/runs/{dss_run}/creators/{top['creator_id']}").json()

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
    seek = api.post("/api/exposure/seek-psi", json=ref | {"s_new": 0.1, "max_watch_loss": 0.05})
    assert seek.status_code == 200 and seek.json()["feasible"]
    status = api.post("/api/exposure/psi-status", json=ref | {"s_new": 0.1, "psi": {"T1": 0.8, "T2": 0.8, "T3": 0.8}})
    assert status.status_code == 200 and len(status.json()["tiers"]) == 3
    sensitivity = api.post("/api/exposure/budget-sweep", json=ref | {"s_new": 0.1, "factors": [0.9, 1.0, 1.1]}).json()
    assert [row["factor"] for row in sensitivity] == [0.9, 1.0, 1.1]
    seek = api.post("/api/exposure/seek-s-new", json=ref | {"max_topup_vnd": 1e12})
    assert seek.status_code == 200 and seek.json()["s_new"] > 0
    assert {m["name"] for m in api.get("/api/models").json()} == {"Pay LP", "B1 keep rates", "B2 uniform scaling", "Plan LP"}


def test_analytics(api):
    for item in api.get("/api/analytics").json():
        assert api.get(f"/api/analytics/{item['name']}?month={MONTH}").status_code == 200
