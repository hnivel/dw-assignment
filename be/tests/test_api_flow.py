"""End-to-end flow through the API on the open month left by the bootstrap.

Needs running databases with bootstrapped data (python -m app.bootstrap); skipped unless DSS_INTEGRATION=1.
"""
import os

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(os.environ.get("DSS_INTEGRATION") != "1", reason="needs bootstrapped databases")

ANALYST, HEAD, FINANCE = ({"X-User": u} for u in ("analyst", "head", "finance"))


@pytest.fixture(scope="module")
def api():
    from app.main import app
    return TestClient(app)


@pytest.fixture(scope="module")
def open_month(api):
    last = api.get("/api/months").json()[-1]
    assert not last["payout_approved"], "re-run python -m app.bootstrap first: the last month must be open"
    return last["month_key"]


def test_payout_flow(api, open_month):
    snapshot = api.post("/api/snapshots", json={"month_key": open_month}, headers=ANALYST).json()
    assert snapshot["dq_passed"] is True

    policy = api.get(f"/api/months/{open_month}").json()["policies"][-1]
    runs = api.post("/api/runs", headers=ANALYST, json={"snapshot_id": snapshot["snapshot_id"],
                                                        "policy_id": policy["policy_id"],
                                                        "policy_version": policy["version"]}).json()["run_ids"]
    assert len(runs) == 3

    compare = api.get(f"/api/months/{open_month}/compare").json()
    accuracy = {k["run_id"]: k["value"] for k in compare["kpis"] if k["kpi_name"] == "budget_accuracy"}
    dss_run = runs[0]
    assert accuracy[dss_run] == pytest.approx(1.0, abs=1e-6)
    violations = {k["run_id"]: k["value"] for k in compare["kpis"] if k["kpi_name"] == "floor_violations"}
    assert violations[dss_run] == 0

    top = api.get(f"/api/runs/{dss_run}/creators?limit=1").json()[0]
    assert api.get(f"/api/runs/{dss_run}/creators/{top['creator_id']}").json()

    assert api.post(f"/api/runs/{dss_run}/approve", json={}, headers=HEAD).status_code == 409   # still a draft
    assert api.post(f"/api/runs/{dss_run}/submit", json={}, headers=ANALYST).status_code == 200
    assert api.post(f"/api/runs/{dss_run}/approve", json={}, headers=FINANCE).status_code == 403  # not the approver
    assert api.post(f"/api/runs/{dss_run}/approve", json={}, headers=HEAD).status_code == 200
    second = runs[1]
    api.post(f"/api/runs/{second}/submit", json={}, headers=ANALYST)
    assert api.post(f"/api/runs/{second}/approve", json={}, headers=HEAD).status_code == 409    # one per month

    export = api.get(f"/api/runs/{dss_run}/export.csv")
    assert export.status_code == 200 and export.text.startswith("creator_id")


def test_exposure_flow(api, open_month):
    base = api.get(f"/api/exposure/{open_month}/baseline?tenure_days=90&psi=0.8").json()
    assert {r["segment_code"] for r in base} >= {"NEW", "T1", "T3"}

    plan = api.post("/api/exposure/plans", headers=ANALYST, json={"month_key": open_month, "s_new": 0.12,
                                                                  "tenure_days": 90, "psi": 0.8, "lambda_max": 1.2}).json()
    assert plan["solver_status"] == "OPTIMAL"
    impossible = api.post("/api/exposure/plans", headers=ANALYST, json={"month_key": open_month, "s_new": 0.99,
                                                                        "tenure_days": 90, "psi": 0.8, "lambda_max": 1.2}).json()
    assert impossible["solver_status"] == "INFEASIBLE"

    api.post(f"/api/plans/{plan['plan_id']}/submit", json={}, headers=ANALYST)
    assert api.post(f"/api/plans/{plan['plan_id']}/approve", json={}, headers=HEAD).status_code == 200
    assert len(api.get(f"/api/exposure/{open_month}/review").json()) >= 3


def test_analytics(api, open_month):
    for item in api.get("/api/analytics").json():
        assert api.get(f"/api/analytics/{item['name']}?month_key={open_month}").status_code == 200
