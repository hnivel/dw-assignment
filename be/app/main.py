"""HTTP API of the DSS. The demo user is chosen in the UI and sent as the X-User header."""
import csv
from typing import Literal
import io
from datetime import timedelta

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ValidationError

from . import etl, months
from .bootstrap import create_policy, simulate as simulate_and_record
from .db import app_db, rows, run_query, source_mysql, warehouse
from .exposure import (PlanError, _inputs as plan_inputs, baseline_with_limit, budget_sensitivity, create_plan,
                       MILLION, new_creator_count, plans, review, what_if)
from .modeling import new_share_from_dose, sweep
from .payout import RunError, create_runs, goal_seek_floor, goal_seek_fund, override_policy, pay, rerun, trial
from .snapshot import approved_run_id, create_snapshot
from .solver import CATEGORIES, new_share_max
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


def _require_open(month_key: int | None = None, snapshot_id: str | None = None) -> None:
    with app_db() as conn:
        paid = conn.execute("SELECT 1 FROM payout_run WHERE status = 'PAID' AND month_key = coalesce(%(m)s::int, "
                            "(SELECT month_key FROM input_snapshot WHERE snapshot_id = %(s)s))",
                            {"m": month_key, "s": snapshot_id}).fetchone()
    if paid:
        raise HTTPException(409, "This month is paid and closed: nothing can be loaded, frozen, calculated or decided for it")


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
    _require_open(month_key)
    if _simulated(month_key):
        raise HTTPException(409, "This month is already simulated")
    previous = months.previous(month_key)
    if previous in planned and not _loaded(previous):
        raise HTTPException(409, f"Load month {previous} through the ETL first")
    return simulate_and_record(month_key, user["user_id"])


@app.get("/api/world/{month_key}/summary")
def simulation_summary(month_key: int):
    with app_db() as conn:
        row = conn.execute("SELECT summary FROM month_simulation WHERE month_key = %s", (month_key,)).fetchone()
    if not row:
        raise HTTPException(404, "This month has not run yet")
    return row["summary"]


@app.post("/api/etl/{month_key}")
def run_etl(month_key: int, user: dict = Depends(require_analyst)):
    _require_open(month_key)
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
    _require_open(body.month_key)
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


PAY_FIELDS = {"fund_vnd", "reserve_ratio", "floor_ratio", "min_videos", "category_rules", "rpm_min_vnd",
              "bonus_max_ratio", "cr_low_ratio", "cr_high_ratio", "topup_tolerance"}
PLAN_FIELDS = {"fund_vnd", "reserve_ratio", "floor_ratio", "d_min"} | {
    f"{band}_t{tier}" for band in ("psi", "upper_band", "min_share") for tier in (1, 2, 3)}


def _check_policy(policy: PolicyIn) -> None:
    if policy.cr_low_ratio >= policy.cr_high_ratio:
        raise HTTPException(422, "CR_0 must be below CR_1")
    for rule in policy.category_rules:
        if rule.category not in CATEGORIES or rule.reference not in CATEGORIES or rule.category == rule.reference:
            raise HTTPException(422, f"A priority rule needs two different categories among {', '.join(CATEGORIES)}")


@app.post("/api/policies")
def post_policy(body: PolicyIn, user: dict = Depends(require_analyst)):
    _require_open(body.month_key)
    _check_policy(body)
    policy_id, version = create_policy(body.month_key, user["user_id"], **body.model_dump(exclude={"month_key"}))
    return {"policy_id": policy_id, "version": version}


def _trial_policy(policy_id: str, version: int, overrides: dict, fields: set[str]) -> dict:
    """The stored policy with the overrides, validated as a new policy version would be."""
    if overrides.keys() - fields:
        raise HTTPException(422, f"Only these fields can be tried here: {', '.join(sorted(fields))}")
    with app_db() as conn:
        base = conn.execute("SELECT * FROM policy WHERE policy_id = %s AND version = %s", (policy_id, version)).fetchone()
    if not base:
        raise HTTPException(404, "Unknown policy")
    try:
        policy = PolicyIn.model_validate({k: base[k] for k in PolicyIn.model_fields} | overrides)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_url=False))
    _check_policy(policy)
    return override_policy(base, {k: v for k, v in policy.model_dump().items() if k in overrides})


class RunIn(BaseModel):
    snapshot_id: str
    policy_id: str
    policy_version: int


@app.post("/api/runs")
def post_runs(body: RunIn, user: dict = Depends(require_analyst)):
    _require_open(snapshot_id=body.snapshot_id)
    try:
        return {"run_ids": create_runs(body.snapshot_id, body.policy_id, body.policy_version, user["user_id"])}
    except RunError as exc:
        raise HTTPException(404, str(exc))


class PayTrialIn(RunIn):
    overrides: dict = {}


@app.post("/api/trials/pay")
def post_pay_trial(body: PayTrialIn, user: dict = Depends(require_analyst)):
    _require_open(snapshot_id=body.snapshot_id)
    policy = _trial_policy(body.policy_id, body.policy_version, body.overrides, PAY_FIELDS)
    try:
        return trial(body.snapshot_id, body.policy_id, body.policy_version, {k: policy[k] for k in body.overrides})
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
    with app_db() as conn:
        prev_run_id = approved_run_id(conn, months.previous(month_key))
    kpis, rpm = run_query(ch, "Q5", {"run_ids": run_ids, "prev_run_id": prev_run_id})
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
    table, key = ("payout_run", "run_id") if object_type == "runs" else ("exposure_plan", "plan_id")
    with app_db() as conn:
        row = conn.execute(f"SELECT month_key FROM {table} WHERE {key} = %s", (object_id,)).fetchone()
    if row:
        _require_open(row["month_key"])
    try:
        return change_status(kinds[object_type], object_id, action, user["user_id"], body.comment)
    except WorkflowError as exc:
        raise HTTPException(exc.status_code, str(exc))


BONUS_SETTINGS = "Largest engagement bonus and the completion range over which it grows"
MODELS = [
    {"name": "Pay LP", "slide": 7, "used_in": "Pay",
     "decisions": ["Rate paid per 1,000 weighted views in each category (r_c)",
                   "Top-up of each protected creator (u_i)"],
     "objective": "First, keep the total top-up as small as possible. Then, letting the top-up grow by at most the "
                  "tolerance ε, keep the largest change of any category rate against last month's rate as small as "
                  "possible.",
     "constraints": ["Budget: pay for views in all categories, plus top-ups and audit adjustments, equals the budget B "
                     "(Σ_c r_c V_c / 1,000 + Σ_i u_i + Σ_i a_i = B)",
                     "Floor: each protected creator receives at least the floor F_i "
                     "(Σ_c r_c v_ic / 1,000 + u_i + a_i ≥ F_i)",
                     "Priority: a prioritised category is paid at least the stated multiple of its reference "
                     "category's rate (r_category ≥ ratio × r_reference)",
                     "No rate falls below the lowest rate r_min, and no top-up is negative"],
     "inputs": ["Weighted qualified views per category and per creator (V_c, v_ic)",
                "Audit adjustment of each creator, frozen with the month (a_i)",
                "Floor of each protected creator: floor ratio × average pay of the paid months among the last three (F_i)",
                "Last month's approved rates (q_c)"],
     "parameters": ["Monthly fund and reserve: B = fund × (1 − reserve) + reserve held back last month", "Floor ratio",
                    "Videos per month to count as active", "Category priorities", "Lowest rate per 1,000 views (r_min)",
                    BONUS_SETTINGS, "Top-up tolerance (ε)"],
     "outputs": ["Rate per category", "Payout per creator: views, top-up and audit adjustment", "KPIs of the run"],
     "model_management": ["Highest floor ratio whose total top-up stays within a limit",
                          "Smallest budget that keeps every rate cut within a limit"]},
    {"name": "B1 keep rates", "slide": 8, "used_in": "Pay", "decisions": [],
     "objective": "Baseline: pay every category at last month's rate. Each creator receives their views at that rate "
                  "plus the audit adjustment, and the total is whatever results.",
     "constraints": [],
     "inputs": ["Weighted qualified views (V_c, v_ic)", "Audit adjustments (a_i)", "Last month's approved rates (q_c)"],
     "parameters": [BONUS_SETTINGS],
     "outputs": ["Payout per creator", "KPIs of the run"]},
    {"name": "B2 uniform scaling", "slide": 8, "used_in": "Pay", "decisions": [],
     "objective": "Baseline: scale all of last month's rates by the same factor so that the total, with the audit "
                  "adjustments, equals the budget B. No creator receives a top-up.",
     "constraints": [],
     "inputs": ["Weighted qualified views (V_c, v_ic)", "Audit adjustments (a_i)", "Last month's approved rates (q_c)"],
     "parameters": ["Monthly fund and reserve"],
     "outputs": ["Payout per creator", "KPIs of the run"]},
    {"name": "Plan LP", "slide": 9, "used_in": "Plan",
     "decisions": ["Impressions planned for each creator group: new creators and tiers 1 to 3 (x_s, in millions)"],
     "objective": "Maximise the expected watch time: the watch time per impression of each group times its planned "
                  "impressions (Σ_s w_s x_s).",
     "constraints": ["Capacity: the planned impressions add up to the forecast capacity T (Σ_s x_s = T)",
                     "Budget: the planned pay stays within the budget B. Each group is priced at its pay per "
                     "impression of the base month scaled by Σ L / T, because the Pay step spreads the same budget "
                     "over more or fewer impressions when the capacity changes (Σ_s p_s x_s × Σ L / T ≤ B)",
                     "New creators receive at least their minimum share of the capacity (x_NEW ≥ s_new × T)",
                     "Each tier keeps at least its lower band of last month's impressions and its minimum share of "
                     "the capacity, and receives at most its upper band (max(ψ_s L_s, σ_s T) ≤ x_s ≤ u_s L_s)"],
     "inputs": ["Impressions, watch time per impression and pay per impression of each group in the base month "
                "(L_s, w_s, p_s)", "Forecast capacity of the plan month (T)",
                "Pay of the protected creators, for the forecast top-up"],
     "parameters": ["Lower band per tier (ψ)", "Upper band per tier (u)", "Minimum share per tier (σ)",
                    "Impressions per new creator (d_min); the new-creator share is s_new = d_min × N_NEW / T",
                    "Monthly fund, reserve and floor ratio"],
     "outputs": ["Planned impressions per group", "Forecast watch time, pay and top-up per group"],
     "model_management": ["What-if over the new-creator share and the lower band",
                          "Budget sensitivity: watch time reached at each fund level"]},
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
def exposure_baseline(month_key: int, policy_id: str, policy_version: int,
                      total_impressions_m: float | None = Query(None, gt=0)):
    return _plan_error(baseline_with_limit, month_key, policy_id, policy_version, total_impressions_m)


class PlanIn(BaseModel):
    month_key: int
    policy_id: str
    policy_version: int
    # Overrides the capacity forecast T (million impressions) for this calculation.
    total_impressions_m: float | None = Field(None, gt=0)


@app.post("/api/exposure/plans")
def post_plan(body: PlanIn, user: dict = Depends(require_analyst)):
    _require_open(body.month_key)
    return _plan_error(create_plan, body.month_key, body.policy_id, body.policy_version, user["user_id"],
                       body.total_impressions_m)


class PlanTrialIn(PlanIn):
    overrides: dict = {}


@app.post("/api/trials/plan")
def post_plan_trial(body: PlanTrialIn, user: dict = Depends(require_analyst)):
    _require_open(body.month_key)
    policy = _trial_policy(body.policy_id, body.policy_version, body.overrides, PLAN_FIELDS)
    inputs = _plan_error(plan_inputs, body.month_key, policy, body.total_impressions_m)[0]
    s_new = new_share_from_dose(float(policy["d_min"]), new_creator_count(body.month_key), inputs.total)
    return sweep(inputs, [s_new], [None])[0] | {
        "s_new_max": new_share_max(inputs.last, inputs.total, inputs.psi, inputs.min_share),
        "budget_vnd": inputs.budget * MILLION}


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
    return _plan_error(what_if, body.month_key, body.policy_id, body.policy_version, body.s_new_values, body.psi_values,
                       body.total_impressions_m)


class BudgetSweepIn(PlanIn):
    s_new: float = Field(ge=0, le=1)
    factors: list[float] = Field(min_length=1, max_length=50)


@app.post("/api/exposure/budget-sweep")
def post_budget_sweep(body: BudgetSweepIn):
    return _plan_error(budget_sensitivity, body.month_key, body.policy_id, body.policy_version, body.s_new, body.factors,
                       body.total_impressions_m)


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
