"""Exposure plans: baseline per segment (Q12, Q13), the 4-variable LP, forecasts, plan vs actual (Q14)."""
import time
from decimal import Decimal

from . import months
from .db import app_db, rows, run_query, warehouse
from .snapshot import approved_run_id
from .solver import solve_exposure

# shortcut: floor ratio for the top-up forecast is fixed here; read it from the month's payout policy if they diverge.
FORECAST_FLOOR_RATIO = 0.9


class PlanError(Exception):
    pass


def baseline(month_key: int, tenure_days: int, psi: float) -> list[dict]:
    """x0, w, p per segment of the month before month_key (Q13), building the segment mart (Q12) if missing."""
    ch = warehouse()
    base_month = months.previous(month_key)
    exists = ch.query("SELECT count() FROM mart_segment_month FINAL WHERE month_key = {m:UInt32} "
                      "AND tenure_threshold_days = {t:UInt16}", parameters={"m": base_month, "t": tenure_days})
    if exists.result_rows[0][0] == 0:
        with app_db() as conn:
            run_id = approved_run_id(conn, base_month)
        if not run_id:
            raise PlanError(f"Month {base_month} has no approved payout run to build the baseline from")
        start, end = months.bounds(base_month)
        run_query(ch, "Q12", {"month_start": start, "month_end": end, "tenure_days": tenure_days, "run_id": run_id})
    return run_query(ch, "Q13", {"baseline_month_key": base_month, "tenure_days": tenure_days, "psi": psi,
                                 "plan_ids": []})[0]


def create_plan(month_key: int, s_new: float, tenure_days: int, psi: float, lambda_max: float, user_id: str) -> dict:
    ch = warehouse()
    base = baseline(month_key, tenure_days, psi)
    if not base:
        raise PlanError("Empty baseline")
    x0 = {r["segment_code"]: float(r["x0_k"]) for r in base}
    w = {r["segment_code"]: float(r["w"]) for r in base}
    p = {r["segment_code"]: float(r["p"]) for r in base}
    budget = rows(ch, "SELECT fund_vnd * (1 - reserve_ratio) AS d FROM fact_fund_budget_month FINAL "
                      "WHERE month_key = {m:UInt32}", {"m": month_key})
    distributable = float(budget[0]["d"]) if budget else 4_800_000_000.0
    began = time.monotonic()
    solution = solve_exposure(x0, w, p, s_new, psi, lambda_max, distributable)
    solve_ms = int((time.monotonic() - began) * 1000)

    with app_db() as conn:
        n = conn.execute("SELECT count(*) AS n FROM exposure_plan WHERE month_key = %s", (month_key,)).fetchone()["n"]
        plan_id = f"EXP-{month_key}-{n + 1:02d}"
        conn.execute(
            "INSERT INTO exposure_plan (plan_id, month_key, baseline_month_key, s_new, tenure_threshold_days, psi, "
            "lambda_max, total_impressions_k, s_new_max, distributable_vnd, solver_status, objective_watch_hours, "
            "solve_time_ms, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (plan_id, month_key, months.previous(month_key), s_new, tenure_days, psi, lambda_max,
             sum(x0.values()), float(base[0]["s_new_max"]), round(distributable), solution.status,
             solution.objective if solution.status == "OPTIMAL" else None, solve_ms, user_id))
        if solution.status == "OPTIMAL":
            _write_segments(ch, conn, plan_id, month_key, tenure_days, x0, w, p, psi, lambda_max, solution.planned_k)
    return {"plan_id": plan_id, "solver_status": solution.status, "planned_k": solution.planned_k}


def _write_segments(ch, conn, plan_id, month_key, tenure_days, x0, w, p, psi, lambda_max, planned):
    multiplier = {g: planned[g] / x0[g] if x0[g] else 0.0 for g in planned}
    start, end = months.bounds(month_key)
    topup = dict.fromkeys(planned, 0.0)
    base_run = approved_run_id(conn, months.previous(month_key))
    if base_run:
        for r in run_query(ch, "exposure_protected", {"month_start": start, "month_end": end,
                                                      "tenure_days": tenure_days, "run_id": base_run})[0]:
            g = r["segment_code"]
            forecast_merit = r["merit_vnd"] * multiplier.get(g, 1.0)
            topup[g] = topup.get(g, 0.0) + max(0.0, FORECAST_FLOOR_RATIO * r["payout_vnd"] - forecast_merit)
    ch.insert("dss_exposure_plan_segment", [
        [plan_id, g, Decimal(f"{x0[g]:.3f}"), Decimal(f"{w[g]:.6f}"), Decimal(f"{p[g]:.6f}"),
         Decimal(f"{planned[g]:.3f}"), Decimal(f"{multiplier[g]:.6f}"),
         g != "NEW" and planned[g] <= psi * x0[g] + 1e-6, g != "NEW" and planned[g] >= lambda_max * x0[g] - 1e-6,
         Decimal(f"{w[g] * planned[g]:.3f}"), Decimal(round(p[g] * planned[g])), Decimal(round(topup.get(g, 0.0))),
         Decimal(f"{multiplier[g] - 1:.6f}")] for g in planned],
        column_names=["plan_id", "segment_code", "baseline_impressions_k", "watch_hours_per_k_impr",
                      "payout_vnd_per_k_impr", "planned_impressions_k", "multiplier", "is_at_lower_band",
                      "is_at_upper_band", "forecast_watch_hours", "forecast_merit_vnd", "forecast_topup_vnd",
                      "income_change_ratio"])


def plans(month_key: int) -> dict:
    with app_db() as conn:
        headers = conn.execute("SELECT * FROM exposure_plan WHERE month_key = %s ORDER BY plan_id", (month_key,)).fetchall()
    segments = run_query(warehouse(), "Q13", {"baseline_month_key": 0, "tenure_days": 0, "psi": 0,
                                              "plan_ids": [h["plan_id"] for h in headers]})[1] if headers else []
    return {"plans": headers, "segments": segments}


def review(month_key: int) -> list[dict]:
    with app_db() as conn:
        plan = conn.execute("SELECT * FROM exposure_plan WHERE month_key = %s AND status = 'APPROVED'",
                            (month_key,)).fetchone()
        run_id = approved_run_id(conn, month_key)
    if not plan:
        raise PlanError(f"Month {month_key} has no approved exposure plan")
    start, end = months.bounds(month_key)
    return run_query(warehouse(), "Q14", {"month_start": start, "month_end": end, "run_id": run_id,
                                          "plan_id": plan["plan_id"], "tenure_days": plan["tenure_threshold_days"]})[0]
