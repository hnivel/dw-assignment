"""HTTP API of the DSS. The demo user is chosen in the UI and sent as the X-User header."""
import csv
import io
from datetime import timedelta

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import months
from .bootstrap import create_policy
from .db import app_db, run_query, warehouse
from .exposure import PlanError, baseline, create_plan, plans, review
from .payout import RunError, create_runs
from .snapshot import approved_run_id, create_snapshot
from .workflow import WorkflowError, change_status

app = FastAPI(title="Creator Resource Allocation DSS")


def current_user(x_user: str = Header(...)) -> dict:
    with app_db() as conn:
        user = conn.execute("SELECT * FROM app_user WHERE user_id = %s", (x_user,)).fetchone()
    if not user:
        raise HTTPException(401, "Unknown user")
    return user


def require_analyst(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "ANALYST":
        raise HTTPException(403, "Only analysts prepare snapshots, runs and plans")
    return user


@app.get("/api/users")
def users():
    with app_db() as conn:
        return conn.execute("SELECT * FROM app_user ORDER BY user_id").fetchall()


@app.get("/api/months")
def month_list():
    keys = [r[0] for r in warehouse().query("SELECT month_key FROM dim_month FINAL ORDER BY month_key").result_rows]
    with app_db() as conn:
        approved = {r["month_key"] for r in conn.execute("SELECT month_key FROM payout_run WHERE status = 'APPROVED'")}
    return [{"month_key": k, "payout_approved": k in approved} for k in keys]


@app.get("/api/months/{month_key}")
def month_overview(month_key: int):
    with app_db() as conn:
        return {
            "snapshots": conn.execute("SELECT * FROM input_snapshot WHERE month_key = %s ORDER BY snapshot_id", (month_key,)).fetchall(),
            "policies": conn.execute("SELECT * FROM payout_policy WHERE month_key = %s ORDER BY policy_id, version", (month_key,)).fetchall(),
            "runs": conn.execute("SELECT * FROM payout_run WHERE month_key = %s ORDER BY run_id", (month_key,)).fetchall(),
            "log": conn.execute("SELECT l.* FROM decision_log l LEFT JOIN payout_run r ON r.run_id = l.object_id "
                                "LEFT JOIN exposure_plan p ON p.plan_id = l.object_id "
                                "WHERE coalesce(r.month_key, p.month_key) = %s ORDER BY changed_at DESC", (month_key,)).fetchall(),
        }


class SnapshotIn(BaseModel):
    month_key: int


@app.post("/api/snapshots")
def post_snapshot(body: SnapshotIn, user: dict = Depends(require_analyst)):
    return create_snapshot(body.month_key, user["user_id"])


class PolicyIn(BaseModel):
    month_key: int
    fund_vnd: float = Field(gt=0)
    reserve_ratio: float = Field(ge=0, le=1)
    floor_ratio: float = Field(ge=0, le=1)
    min_videos: int = Field(ge=0)
    edu_multiplier: float = Field(ge=0)
    rpm_min_vnd: float = Field(ge=0)
    bonus_max_ratio: float = Field(ge=0, le=1)
    cr_low_ratio: float = Field(ge=0, le=1)
    cr_high_ratio: float = Field(ge=0, le=1)
    topup_tolerance: float = Field(ge=0, le=1)


@app.post("/api/policies")
def post_policy(body: PolicyIn, user: dict = Depends(require_analyst)):
    if body.cr_low_ratio >= body.cr_high_ratio:
        raise HTTPException(422, "CR_0 must be below CR_1")
    values = body.model_dump(exclude={"month_key"})
    policy_id, version = create_policy(body.month_key, user["user_id"], **values)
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


class DecisionIn(BaseModel):
    comment: str = ""


@app.post("/api/{object_type}/{object_id}/{action}")
def decide(object_type: str, object_id: str, action: str, body: DecisionIn, user: dict = Depends(current_user)):
    kinds = {"runs": "PAYOUT_RUN", "plans": "EXPOSURE_PLAN"}
    if object_type not in kinds or action not in ("submit", "approve", "reject"):
        raise HTTPException(404, "Unknown action")
    try:
        return change_status(kinds[object_type], object_id, action, user["user_id"], body.comment)
    except WorkflowError as exc:
        raise HTTPException(exc.status_code, str(exc))


@app.get("/api/runs/{run_id}/export.csv")
def export_run(run_id: str):
    with app_db() as conn:
        run = conn.execute("SELECT status FROM payout_run WHERE run_id = %s", (run_id,)).fetchone()
    if not run or run["status"] != "APPROVED":
        raise HTTPException(409, "Only an approved run can be exported")
    data = run_query(warehouse(), "Q11", {"run_id": run_id})[0]
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(data[0]) if data else ["creator_id"])
    writer.writeheader()
    writer.writerows(data)
    return StreamingResponse(iter([out.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename={run_id}.csv"})


@app.get("/api/exposure/{month_key}/baseline")
def exposure_baseline(month_key: int, tenure_days: int = 90, psi: float = 0.8):
    try:
        return baseline(month_key, tenure_days, psi)
    except PlanError as exc:
        raise HTTPException(409, str(exc))


class PlanIn(BaseModel):
    month_key: int
    s_new: float = Field(ge=0, le=1)
    tenure_days: int = Field(gt=0)
    psi: float = Field(ge=0, le=1)
    lambda_max: float = Field(ge=1)


@app.post("/api/exposure/plans")
def post_plan(body: PlanIn, user: dict = Depends(require_analyst)):
    try:
        return create_plan(body.month_key, body.s_new, body.tenure_days, body.psi, body.lambda_max, user["user_id"])
    except PlanError as exc:
        raise HTTPException(409, str(exc))


@app.get("/api/exposure/{month_key}/plans")
def exposure_plans(month_key: int):
    return plans(month_key)


@app.get("/api/exposure/{month_key}/review")
def exposure_review(month_key: int):
    try:
        return review(month_key)
    except PlanError as exc:
        raise HTTPException(409, str(exc))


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
def analytics(name: str, month_key: int):
    if name not in ANALYSES:
        raise HTTPException(404, "Unknown analysis")
    start, end = months.bounds(month_key)
    cohort_start = months.bounds(months.previous(months.previous(month_key)))[0]
    with app_db() as conn:
        approved = [r["run_id"] for r in conn.execute("SELECT run_id FROM payout_run WHERE status = 'APPROVED'")]
        run_id = approved_run_id(conn, month_key)
    params = {"month_start": start, "month_end": end, "quarter_start": months.bounds(month_key - 2)[0]
              if month_key % 100 > 2 else start, "quarter_end": end, "n_min": 8, "cohort_start": cohort_start,
              "cohort_end": cohort_start + timedelta(days=27), "run_ids": approved, "min_income_vnd": 1_000_000,
              "run_id": run_id}
    return run_query(warehouse(), name, params)[0]
