"""The monthly cycle through the API on the open month of a small bootstrap (300 creators, January and February
replayed, March open): plan, simulate, ETL, snapshot, runs, approval rules, Finance pay, rerun, goal-seek.

Needs running ClickHouse, PostgreSQL and MySQL; skipped unless DSS_INTEGRATION=1. Resets the demo databases.
"""
import csv
import io
import math
import os
import re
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


def test_paid_month_is_closed(api):
    paid_month = 202602
    overview = api.get(f"/api/months/{paid_month}/overview").json()
    policy, snapshot = overview["policies"][-1], overview["snapshots"][-1]
    ref = {"month_key": paid_month, "policy_id": policy["policy_id"], "policy_version": policy["version"]}
    run = {"snapshot_id": snapshot["snapshot_id"], "policy_id": policy["policy_id"], "policy_version": policy["version"]}
    before = (len(overview["policies"]), len(overview["snapshots"]), len(overview["runs"]), len(overview["plans"]))
    writes = [
        ("/api/world/202602/simulate", {}), ("/api/etl/202602", {}), ("/api/snapshots", {"month_key": paid_month}),
        ("/api/policies", {k: v for k, v in policy.items() if k in POLICY_FIELDS} | {"month_key": paid_month}),
        ("/api/runs", run), ("/api/trials/pay", run), ("/api/exposure/plans", ref), ("/api/trials/plan", ref),
    ]
    for path, body in writes:
        response = api.post(path, json=body, headers=ANALYST)
        assert response.status_code == 409 and "closed" in response.json()["detail"], path
    overview = api.get(f"/api/months/{paid_month}/overview").json()
    assert before == (len(overview["policies"]), len(overview["snapshots"]), len(overview["runs"]), len(overview["plans"]))
    draft = next(r for r in overview["runs"] if r["status"] == "DRAFT")
    response = api.post(f"/api/decisions/runs/{draft['run_id']}/submit", json={}, headers=ANALYST)
    assert response.status_code == 409 and "closed" in response.json()["detail"]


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

    simulated = api.post(f"/api/world/{MONTH}/simulate", headers=ANALYST)
    assert simulated.status_code == 200
    assert api.get(f"/api/world/{MONTH}/summary").json() == simulated.json()
    assert api.post(f"/api/world/{MONTH}/simulate", headers=ANALYST).status_code == 409
    assert api.post(f"/api/etl/{MONTH}", headers=ANALYST).status_code == 200
    assert api.get(f"/api/etl/{MONTH}/layers").json()["batches"]

    snapshot = api.post("/api/snapshots", json={"month_key": MONTH}, headers=ANALYST).json()
    assert snapshot["dq_passed"] is True
    assert snapshot["dq_rule_version"] == api.get("/api/dq-rules").json()[0]["version"]
    assert [c["check_id"] for c in snapshot["dq_report"]] == [
        "DQ_NO_CREATOR", "DQ_LAYERS", "DQ_UNMAPPED", "DQ_BUDGET", "DQ_PENDING", "DQ_RUN_DUPLICATE"]
    runs = api.post("/api/runs", headers=ANALYST, json={"snapshot_id": snapshot["snapshot_id"],
                                                        "policy_id": policy["policy_id"],
                                                        "policy_version": policy["version"]}).json()["run_ids"]
    assert len(runs) == 3
    dss_run, second = runs[0], runs[1]

    kpis = {(k["run_id"], k["kpi_name"]): k["value"] for k in api.get(f"/api/months/{MONTH}/compare").json()["kpis"]}
    assert kpis[(dss_run, "budget_accuracy")] == pytest.approx(1.0, abs=1e-11)   # to the VND
    assert kpis[(dss_run, "floor_violations")] == 0
    assert kpis[(dss_run, "category_rules_broken")] == 0
    assert kpis[(dss_run, "max_rpm_change")] == pytest.approx(
        max(kpis[(dss_run, "max_rate_cut")], kpis[(dss_run, "max_rate_rise")]))
    assert (kpis[(dss_run, "total_topup_vnd")] > 0) == (kpis[(dss_run, "creators_topped_up")] > 0)
    views = [r for r in api.get(f"/api/months/{MONTH}/compare").json()["rpm"] if r["run_id"] == dss_run]
    assert sum(float(r["weighted_qviews_k"]) for r in views) > 0
    assert sum(float(r["weighted_qviews_prev_k"]) for r in views) > 0   # February's approved run

    top = api.get(f"/api/runs/{dss_run}/creators?limit=1").json()[0]
    assert api.get(f"/api/runs/{dss_run}/creators/{top['creator_id']}").json()
    protected = next(c for c in api.get(f"/api/runs/{dss_run}/creators?limit=1000").json() if c["is_protected"])
    explained = api.get(f"/api/runs/{dss_run}/creators/{protected['creator_id']}").json()[0]
    assert float(explained["floor_vnd"]) == math.ceil(float(policy["floor_ratio"]) * float(explained["payout_avg3_vnd"]))
    assert {"gross_qviews", "net_qviews_k", "weighted_qviews_k"} <= explained.keys()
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
    assert api.post(f"/api/decisions/runs/{second}/reject", json={"comment": "Another run is approved"},
                    headers=APPROVER).status_code == 200
    log = api.get(f"/api/months/{MONTH}/overview").json()["log"]
    assert any(e["object_id"] == second and e["to_status"] == "REJECTED" and e["comment"] == "Another run is approved"
               for e in log)


def stored_rows() -> tuple:
    from app.db import app_db, warehouse
    with app_db() as conn:
        counts = tuple(conn.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"] for t in ("payout_run", "exposure_plan"))
    return counts + (warehouse().query("SELECT count() FROM dss_kpi_result").result_rows[0][0],)


def test_trials_are_not_stored(api, policy):
    compare = api.get(f"/api/months/{MONTH}/compare").json()
    dss_run = next(r for r in compare["runs"] if r["scenario"] == "DSS_LP")
    base = {"snapshot_id": dss_run["snapshot_id"], "policy_id": dss_run["policy_id"],
            "policy_version": dss_run["policy_version"]}
    before = stored_rows()

    trial = api.post("/api/trials/pay", json=base, headers=ANALYST).json()
    assert trial["solver_status"] == "OPTIMAL" and trial["error"] is None
    official = {k["kpi_name"]: k["value"] for k in compare["kpis"] if k["run_id"] == dss_run["run_id"]}
    assert {k: trial["kpis"][k] for k in official} == pytest.approx(official, rel=1e-9, abs=1e-9)
    rates = {r["category_code"]: (float(r["rpm_prev_vnd"]), float(r["rpm_vnd"]))
             for r in compare["rpm"] if r["run_id"] == dss_run["run_id"]}
    assert {r["category"]: (r["last_month_rpm"], r["trial_rpm"]) for r in trial["rates"]} == pytest.approx(rates)

    no_floor = api.post("/api/trials/pay", json=base | {"overrides": {"floor_ratio": 0.0}}, headers=ANALYST).json()
    full_floor = api.post("/api/trials/pay", json=base | {"overrides": {"floor_ratio": 1.0}}, headers=ANALYST).json()
    assert no_floor["kpis"]["total_topup_vnd"] == 0 < full_floor["kpis"]["total_topup_vnd"]
    tiny_fund = api.post("/api/trials/pay", json=base | {"overrides": {"fund_vnd": 1}}, headers=ANALYST).json()
    assert tiny_fund["error"] and tiny_fund["kpis"] is None

    plan = api.get(f"/api/exposure/{MONTH}/plans").json()
    stored_plan = plan["plans"][-1]
    ref = {"month_key": MONTH, "policy_id": stored_plan["policy_id"], "policy_version": stored_plan["policy_version"]}
    plan_trial = api.post("/api/trials/plan", json=ref, headers=ANALYST).json()
    planned = {s["segment_code"]: float(s["planned_impressions_m"]) for s in plan["segments"]
               if s["plan_id"] == stored_plan["plan_id"]}
    assert plan_trial["impressions"] == pytest.approx(planned, abs=1e-5)
    assert plan_trial["watch_time"] * 1e6 == pytest.approx(float(stored_plan["watch_time_s"]))
    assert plan_trial["s_new_max"] == pytest.approx(float(stored_plan["s_new_max"]))
    assert plan_trial["budget_vnd"] == pytest.approx(float(stored_plan["distributable_vnd"]))
    capacity = 1.1 * float(stored_plan["total_impressions_m"])
    more_traffic = api.post("/api/trials/plan", json=ref | {"total_impressions_m": capacity}, headers=ANALYST).json()
    assert sum(more_traffic["impressions"].values()) == pytest.approx(capacity)
    baseline = api.get(f"/api/exposure/{MONTH}/baseline", params={**ref, "total_impressions_m": capacity}).json()
    assert float(baseline[0]["total_impressions_m"]) == pytest.approx(capacity)
    assert stored_rows() == before

    for user in (APPROVER, FINANCE):
        assert api.post("/api/trials/pay", json=base, headers=user).status_code == 403
        assert api.post("/api/trials/plan", json=ref, headers=user).status_code == 403
    for overrides in ({"cr_low_ratio": 0.9}, {"floor_ratio": 1.5},
                      {"category_rules": [{"category": "EDU", "reference": "EDU", "ratio": 1.2}]}, {"d_min": 1}):
        assert api.post("/api/trials/pay", json=base | {"overrides": overrides}, headers=ANALYST).status_code == 422
    assert api.post("/api/trials/plan", json=ref | {"overrides": {"psi_t1": 2}}, headers=ANALYST).status_code == 422


def test_finance_pays_and_closes_the_month(api):
    dss_run = next(r["run_id"] for r in api.get(f"/api/runs?month={MONTH}").json() if r["status"] == "APPROVED")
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
    exported = list(csv.DictReader(io.StringIO(api.get(f"/api/runs/{dss_run}/export").text)))
    assert exported and all(re.fullmatch(r"-?\d+", r[k]) for r in exported
                            for k in ("payout_gross_vnd", "topup_vnd", "audit_adjustment_vnd", "payout_net_vnd"))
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
