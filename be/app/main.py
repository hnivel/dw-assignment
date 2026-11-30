"""HTTP API of the DSS. The demo user is chosen in the UI and sent as the X-User header."""
import csv
from typing import Literal
import io
from datetime import timedelta

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import etl, months, world
from .bootstrap import create_policy
from .db import app_db, rows, run_query, source_mysql, warehouse
from .exposure import (PlanError, baseline_with_limit, budget_sensitivity, create_plan, planned_impressions, plans,
                       review, what_if)
from .payout import RunError, create_runs, goal_seek_floor, goal_seek_fund, pay, rerun
from .snapshot import approved_run_id, create_snapshot
from .solver import CATEGORIES
from .workflow import WorkflowError, change_status

app = FastAPI(title="Creator Resource Allocation DSS")


def current_user(x_user: str = Header(...)) -> dict:
    with app_db() as conn:
        user = conn.execute("SELECT * FROM app_user WHERE user_id = %s", (x_user,)).fetchone()
    if not user:
        raise HTTPException(401, "Unknown user")
    return user


def require_role(role: str):
    def check(user: dict = Depends(current_user)) -> dict:
        if user["role"] != role:
            raise HTTPException(403, f"Only the {role.lower()} can do this")
        return user
    return check


require_analyst = require_role("ANALYST")
require_finance = require_role("FINANCE")


def require_business(user: dict = Depends(current_user)) -> dict:
    if user["role"] not in ("APPROVER", "FINANCE"):
        raise HTTPException(403, "Only the approver or Finance can change the business limits of the quality gate")
    return user


@app.get("/api/users")
def users():
    with app_db() as conn:
        return conn.execute("SELECT * FROM app_user ORDER BY user_id").fetchall()


def _planned_months() -> list[int]:
    with source_mysql("finance") as conn, conn.cursor() as cur:
        cur.execute("SELECT period FROM fund_budget ORDER BY period")
        return [int(period.replace("-", "")) for (period,) in cur.fetchall()]


def _simulated(month_key: int) -> bool:
    start, end = months.bounds(month_key)
    with source_mysql("content_distribution") as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM impression_daily WHERE statDate BETWEEN %s AND %s LIMIT 1", (start, end))
        return cur.fetchone() is not None


def _batch_prefix(month_key: int) -> str:
    return f"ETL-{months.default_tau(month_key):%Y%m%d%H%M}-"


def _loaded(month_key: int) -> bool:
    return warehouse().query("SELECT count() FROM etl_batch_count WHERE startsWith(batch_id, {p:String})",
                             parameters={"p": _batch_prefix(month_key)}).result_rows[0][0] > 0


@app.get("/api/months")
def month_list():
    with app_db() as conn:
        plan_approved = {r["month_key"] for r in conn.execute("SELECT month_key FROM exposure_plan WHERE status = 'APPROVED'")}
        snapshots = {r["month_key"] for r in conn.execute("SELECT month_key FROM input_snapshot")}
        runs = {r["month_key"]: r["status"] for r in conn.execute(
            "SELECT month_key, status FROM payout_run WHERE status IN ('APPROVED', 'PAID')")}
    return [{"month_key": k, "plan_approved": k in plan_approved, "simulated": _simulated(k), "loaded": _loaded(k),
             "snapshot": k in snapshots, "payout_approved": k in runs, "paid": runs.get(k) == "PAID"}
            for k in _planned_months()]


@app.get("/api/months/{month_key}/overview")
def month_overview(month_key: int):
    with app_db() as conn:
        return {
            "snapshots": conn.execute("SELECT * FROM input_snapshot WHERE month_key = %s ORDER BY snapshot_id", (month_key,)).fetchall(),
            "policies": conn.execute("SELECT * FROM policy WHERE month_key = %s ORDER BY policy_id, version", (month_key,)).fetchall(),
            "runs": conn.execute("SELECT * FROM payout_run WHERE month_key = %s ORDER BY run_id", (month_key,)).fetchall(),
            "plans": conn.execute("SELECT * FROM exposure_plan WHERE month_key = %s ORDER BY plan_id", (month_key,)).fetchall(),
            "log": conn.execute("SELECT l.* FROM decision_log l LEFT JOIN payout_run r ON r.run_id = l.object_id "
                                "LEFT JOIN exposure_plan p ON p.plan_id = l.object_id "
                                "WHERE coalesce(r.month_key, p.month_key) = %s ORDER BY changed_at DESC", (month_key,)).fetchall(),
        }


@app.post("/api/world/{month_key}/simulate")
def simulate(month_key: int, user: dict = Depends(require_analyst)):
    planned = _planned_months()
    if month_key not in planned:
        raise HTTPException(404, "Month outside the simulated horizon")
    if _simulated(month_key):
        raise HTTPException(409, "This month is already simulated")
    previous = months.previous(month_key)
    if previous in planned and not _loaded(previous):
        raise HTTPException(409, f"Load month {previous} through the ETL first")
    return world.simulate_month(month_key, planned_impressions(month_key))


@app.post("/api/etl/{month_key}")
def run_etl(month_key: int, user: dict = Depends(require_analyst)):
    as_of = months.default_tau(month_key)
    return {"as_of": as_of, "counts": etl.run(as_of)}


@app.get("/api/etl/{month_key}/layers")
def etl_layers(month_key: int):
    ch = warehouse()
    return {
        "batches": rows(ch, "SELECT batch_id, as_of, table_name, layer, row_count FROM etl_batch_count "
                            "WHERE startsWith(batch_id, {prefix:String}) ORDER BY batch_id, table_name, layer",
                        {"prefix": _batch_prefix(month_key)}),
        "rejects": rows(ch, "SELECT source_table, rule_id, count() AS rows FROM stg_rejected FINAL WHERE NOT resolved "
                            "GROUP BY source_table, rule_id ORDER BY source_table, rule_id", {}),
    }


class SnapshotIn(BaseModel):
    month_key: int


@app.post("/api/snapshots")
def post_snapshot(body: SnapshotIn, user: dict = Depends(require_analyst)):
    return create_snapshot(body.month_key, user["user_id"])


class DqRulesIn(BaseModel):
    unmapped_max_share: float = Field(ge=0, le=1)
    reserve_max_ratio: float = Field(ge=0, le=1)
    fund_change_max_ratio: float = Field(ge=0)
    pending_max_share: float = Field(ge=0, le=1)


@app.get("/api/dq-rules")
def get_dq_rules():
    with app_db() as conn:
        return conn.execute("SELECT * FROM dq_rule_set ORDER BY version DESC").fetchall()


@app.post("/api/dq-rules")
def post_dq_rules(body: DqRulesIn, user: dict = Depends(require_business)):
    with app_db() as conn:
        version = conn.execute("INSERT INTO dq_rule_set (version, unmapped_max_share, reserve_max_ratio, "
                               "fund_change_max_ratio, pending_max_share, created_by) "
                               "SELECT coalesce(max(version), 0) + 1, %(unmapped_max_share)s, %(reserve_max_ratio)s, "
                               "%(fund_change_max_ratio)s, %(pending_max_share)s, %(user)s FROM dq_rule_set "
                               "RETURNING version", body.model_dump() | {"user": user["user_id"]}).fetchone()["version"]
    return {"version": version}


class CategoryRule(BaseModel):
    category: str
    reference: str
    ratio: float = Field(gt=0)


class PolicyIn(BaseModel):
    month_key: int
    fund_vnd: float = Field(gt=0)
    reserve_ratio: float = Field(ge=0, le=1)
    floor_ratio: float = Field(ge=0, le=1)
    min_videos: int = Field(ge=0)
    category_rules: list[CategoryRule] = []
    rpm_min_vnd: float = Field(ge=0)
    bonus_max_ratio: float = Field(ge=0, le=1)
    cr_low_ratio: float = Field(ge=0, le=1)
    cr_high_ratio: float = Field(ge=0, le=1)
    topup_tolerance: float = Field(ge=0, le=1)
    psi_t1: float = Field(ge=0, le=1)
    psi_t2: float = Field(ge=0, le=1)
    psi_t3: float = Field(ge=0, le=1)
    upper_band_t1: float = Field(ge=1)
    upper_band_t2: float = Field(ge=1)
    upper_band_t3: float = Field(ge=1)
    min_share_t1: float = Field(0.0, ge=0, le=1)
    min_share_t2: float = Field(0.0, ge=0, le=1)
    min_share_t3: float = Field(0.0, ge=0, le=1)
    d_min: float = Field(ge=0)


@app.get("/api/policies")
def get_policies(month: int | None = None):
    with app_db() as conn:
        return conn.execute("SELECT * FROM policy WHERE %(m)s::int IS NULL OR month_key = %(m)s "
                            "ORDER BY month_key, policy_id, version", {"m": month}).fetchall()


@app.post("/api/policies")
def post_policy(body: PolicyIn, user: dict = Depends(require_analyst)):
    if body.cr_low_ratio >= body.cr_high_ratio:
        raise HTTPException(422, "CR_0 must be below CR_1")
    for rule in body.category_rules:
        if rule.category not in CATEGORIES or rule.reference not in CATEGORIES or rule.category == rule.reference:
            raise HTTPException(422, f"A priority rule needs two different categories among {', '.join(CATEGORIES)}")
    policy_id, version = create_policy(body.month_key, user["user_id"], **body.model_dump(exclude={"month_key"}))
    return {"policy_id": policy_id, "version": version}


class RunIn(BaseModel):
    snapshot_id: str
    policy_id: str
    policy_version: int


@app.post("/api/runs")
def post_runs(body: RunIn, user: dict = Depends(require_analyst)):
    try:
        return {"run_ids": create_runs(body.snapshot_id, body.policy_id, body.policy_version, user["user_id"])}
    except RunError as exc:
        raise HTTPException(404, str(exc))


@app.get("/api/runs")
def run_registry(month: int | None = None):
    with app_db() as conn:
        return conn.execute(
            "SELECT run_id, month_key, scenario, solver_status, status, snapshot_id, policy_id, policy_version, "
            "solve_time_ms, adjustment_total_vnd, created_by, created_at, decided_by, decided_at, paid_by, paid_at "
            "FROM payout_run WHERE %(m)s::int IS NULL OR month_key = %(m)s ORDER BY run_id", {"m": month}).fetchall()


@app.get("/api/months/{month_key}/compare")
def compare_runs(month_key: int):
    with app_db() as conn:
        runs = conn.execute("SELECT run_id, scenario, status, solver_status, snapshot_id, policy_id, policy_version "
                            "FROM payout_run WHERE month_key = %s AND solver_status <> 'INFEASIBLE' ORDER BY run_id",
                            (month_key,)).fetchall()
    run_ids = [r["run_id"] for r in runs]
    if not run_ids:
        return {"runs": [], "kpis": [], "rpm": [], "income": []}
    ch = warehouse()
    kpis, rpm = run_query(ch, "Q5", {"run_ids": run_ids})
    income = run_query(ch, "Q6", {"run_ids": run_ids})[0]
    return {"runs": runs, "kpis": kpis, "rpm": rpm, "income": income}


@app.get("/api/runs/{run_id}/creators")
def run_creators(run_id: str, limit: int = 200):
    return run_query(warehouse(), "run_creators", {"run_id": run_id, "limit": limit})[0]


@app.get("/api/runs/{run_id}/creators/{creator_id}")
def explain_creator(run_id: str, creator_id: str):
    with app_db() as conn:
        run = conn.execute("SELECT snapshot_id FROM payout_run WHERE run_id = %s", (run_id,)).fetchone()
    if not run:
        raise HTTPException(404, "Unknown run")
    return run_query(warehouse(), "Q7", {"run_id": run_id, "creator_id": creator_id, "snapshot_id": run["snapshot_id"]})[0]


@app.post("/api/runs/{run_id}/rerun")
def post_rerun(run_id: str):
    try:
        return rerun(run_id)
    except RunError as exc:
        raise HTTPException(404, str(exc))


class SeekFloorIn(BaseModel):
    max_topup_vnd: float = Field(ge=0)


@app.post("/api/runs/{run_id}/seek-floor")
def post_seek_floor(run_id: str, body: SeekFloorIn):
    try:
        return goal_seek_floor(run_id, body.max_topup_vnd)
    except RunError as exc:
        raise HTTPException(404, str(exc))


class SeekFundIn(BaseModel):
    max_rate_cut: float = Field(ge=0, le=1)


@app.post("/api/runs/{run_id}/seek-fund")
def post_seek_fund(run_id: str, body: SeekFundIn):
    try:
        return goal_seek_fund(run_id, body.max_rate_cut)
    except RunError as exc:
        raise HTTPException(404, str(exc))


@app.post("/api/runs/{run_id}/pay")
def post_pay(run_id: str, user: dict = Depends(require_finance)):
    try:
        return pay(run_id, user["user_id"])
    except WorkflowError as exc:
        raise HTTPException(exc.status_code, str(exc))


@app.get("/api/runs/{run_id}/export")
def export_run(run_id: str):
    with app_db() as conn:
        run = conn.execute("SELECT status FROM payout_run WHERE run_id = %s", (run_id,)).fetchone()
    if not run or run["status"] not in ("APPROVED", "PAID"):
        raise HTTPException(409, "Only an approved run can be exported")
    data = run_query(warehouse(), "Q11", {"run_id": run_id})[0]
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(data[0]) if data else ["creator_id"])
    writer.writeheader()
    writer.writerows(data)
    return StreamingResponse(iter([out.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename={run_id}.csv"})


class DecisionIn(BaseModel):
    comment: str = ""


@app.post("/api/decisions/{object_type}/{object_id}/{action}")
def decide(object_type: str, object_id: str, action: str, body: DecisionIn, user: dict = Depends(current_user)):
    kinds = {"runs": "PAYOUT_RUN", "plans": "EXPOSURE_PLAN"}
    if object_type not in kinds or action not in ("submit", "approve", "reject"):
        raise HTTPException(404, "Unknown action")
    try:
        return change_status(kinds[object_type], object_id, action, user["user_id"], body.comment)
    except WorkflowError as exc:
        raise HTTPException(exc.status_code, str(exc))


MODELS = [
    {"name": "Pay LP", "slide": 7, "used_in": "Pay",
     "decisions": ["r_c: rate per 1,000 weighted views of category c", "u_i: top-up of protected creator i"],
     "objective": "Stage 1: minimise the total top-up U = sum u_i. Stage 2: keep U within (1 + epsilon) U* and "
                  "minimise delta, the largest relative change of r_c against last month's rate q_c.",
     "constraints": ["sum_c r_c V_c / 1000 + sum_i u_i + sum_i a_i = B",
                     "for protected i: sum_c r_c v_ic / 1000 + u_i + a_i >= F_i",
                     "for each priority rule: r_category >= ratio x r_reference", "r_c >= r_min", "u_i >= 0"],
     "inputs": ["V_c, v_ic: weighted qualified views (Q3)", "a_i: audit adjustment frozen in the snapshot (Q2)",
                "F_i = floor_ratio x mean pay of the paid months among the last three (Q2, Q3)", "q_c: last month's approved rates"],
     "parameters": ["fund_vnd", "reserve_ratio (B = fund x (1 - reserve) + reserve held back last month)", "floor_ratio", "min_videos",
                    "category_rules (priority rules between categories)", "rpm_min_vnd (r_min)", "bonus_max_ratio", "cr_low_ratio", "cr_high_ratio",
                    "topup_tolerance (epsilon)"],
     "outputs": ["dss_run_category_rpm", "dss_run_creator_category", "dss_run_creator_payout", "dss_kpi_result"],
     "model_management": ["goal-seek the largest floor ratio within a top-up limit", "goal-seek the smallest budget that limits the largest rate cut"]},
    {"name": "B1 keep rates", "slide": 8, "used_in": "Pay", "decisions": [],
     "objective": "Baseline: pay every category at last month's rate q_c; pay_i = merit + a_i; the total floats.",
     "constraints": [], "inputs": ["V_c, v_ic", "a_i", "q_c"], "parameters": ["bonus_max_ratio", "cr_low_ratio",
                                                                            "cr_high_ratio"],
     "outputs": ["dss_run_creator_payout", "dss_kpi_result"]},
    {"name": "B2 uniform scaling", "slide": 8, "used_in": "Pay", "decisions": [],
     "objective": "Baseline: scale every q_c by (B - sum a_i) / sum_c q_c V_c / 1000 so the total equals B; "
                  "no top-ups.",
     "constraints": [], "inputs": ["V_c, v_ic", "a_i", "q_c"], "parameters": ["fund_vnd", "reserve_ratio"],
     "outputs": ["dss_run_creator_payout", "dss_kpi_result"]},
    {"name": "Plan LP", "slide": 9, "used_in": "Plan",
     "decisions": ["x_s: impressions (millions) planned for segment s in NEW, T1, T2, T3"],
     "objective": "Maximise watch time sum_s w_s x_s.",
     "constraints": ["sum_s x_s = T", "sum_s p_s x_s <= B", "x_NEW >= s_new T",
                     "max(psi_s L_s, min_share_s T) <= x_s <= upper_band_s L_s for s in T1, T2, T3"],
     "inputs": ["L_s, w_s, p_s of the base month (Q12, Q13)", "T: capacity forecast of the plan month (Q13)",
                "protected creators' merit and pay for the forecast top-up"],
     "parameters": ["psi_t1..t3", "upper_band_t1..t3", "min_share_t1..t3", "d_min (s_new = d_min x N_NEW / T)", "fund_vnd", "reserve_ratio", "floor_ratio"],
     "outputs": ["exposure_plan", "dss_exposure_plan_segment"],
     "model_management": ["what-if sweep over s_new and psi", "budget sensitivity (fund -> watch time)"]},
]


@app.get("/api/models")
def models():
    return MODELS


def _plan_error(func, *args):
    try:
        return func(*args)
    except PlanError as exc:
        raise HTTPException(409, str(exc))


@app.get("/api/exposure/{month_key}/baseline")
def exposure_baseline(month_key: int, policy_id: str, policy_version: int):
    return _plan_error(baseline_with_limit, month_key, policy_id, policy_version)


class PlanIn(BaseModel):
    month_key: int
    policy_id: str
    policy_version: int


@app.post("/api/exposure/plans")
def post_plan(body: PlanIn, user: dict = Depends(require_analyst)):
    return _plan_error(create_plan, body.month_key, body.policy_id, body.policy_version, user["user_id"])


@app.get("/api/exposure/{month_key}/plans")
def exposure_plans(month_key: int):
    return plans(month_key)


@app.get("/api/exposure/{month_key}/review")
def exposure_review(month_key: int):
    return _plan_error(review, month_key)


class SweepIn(PlanIn):
    s_new_values: list[float] = Field(min_length=1, max_length=200)
    psi_values: list[float | None] = Field(min_length=1, max_length=50)


@app.post("/api/exposure/sweep")
def post_sweep(body: SweepIn):
    return _plan_error(what_if, body.month_key, body.policy_id, body.policy_version, body.s_new_values, body.psi_values)


class BudgetSweepIn(PlanIn):
    s_new: float = Field(ge=0, le=1)
    factors: list[float] = Field(min_length=1, max_length=50)


@app.post("/api/exposure/budget-sweep")
def post_budget_sweep(body: BudgetSweepIn):
    return _plan_error(budget_sensitivity, body.month_key, body.policy_id, body.policy_version, body.s_new, body.factors)


ANALYSES = {
    "Q10": "Tier-1 churn in the quarter ending this month",
    "Q15": "New creators who joined two months before this month",
    "X1": "Recommender experiment: click rate by model version",
    "X2": "Traffic concentration",
    "X4": "Viewing quality by device and app version",
    "X5": "Payout by province (approved run)",
    "X6": "Data freshness per source",
}


@app.get("/api/analytics")
def analytics_list():
    return [{"name": k, "title": v} for k, v in ANALYSES.items()]


@app.get("/api/analytics/{name}")
def analytics(name: str, month: int):
    if name not in ANALYSES:
        raise HTTPException(404, "Unknown analysis")
    start, end = months.bounds(month)
    cohort_start = months.bounds(months.previous(months.previous(month)))[0]
    with app_db() as conn:
        approved = [r["run_id"] for r in conn.execute("SELECT run_id FROM payout_run WHERE status IN ('APPROVED', 'PAID')")]
        run_id = approved_run_id(conn, month)
    params = {"month_start": start, "month_end": end, "quarter_start": months.bounds(month - 2)[0]
              if month % 100 > 2 else start, "quarter_end": end, "n_min": 8, "cohort_start": cohort_start,
              "cohort_end": cohort_start + timedelta(days=27), "run_ids": approved, "min_income_vnd": 1_000_000,
              "run_id": run_id}
    return run_query(warehouse(), name, params)[0]
