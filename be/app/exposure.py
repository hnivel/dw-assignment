"""Exposure plans (slide 9): baseline per segment (Q12, Q13), the Plan LP from a policy, what-if and goal-seek,
plan vs actual (Q14). Units follow the slides: impressions in millions, w in seconds and p in VND per impression,
so the LP budget is in million VND."""
import time
from decimal import Decimal

from . import months
from .db import app_db, run_query, warehouse
from .modeling import PlanInputs, budget_sweep, common_psi, new_share_from_dose, seek_s_new, sweep, tier_status
from .snapshot import approved_run_id, reserve_carry_in
from .solver import forecast_topup, lower_bounds, new_share_max, solve_plan

MILLION = 1_000_000
TIERS = ("T1", "T2", "T3")


class PlanError(Exception):
    pass


def baseline(month_key: int) -> list[dict]:
    """L, w, p per segment of the month before month_key, with T of month_key (Q13); builds the segment mart of
    the base month from its approved run (Q12) when missing."""
    ch = warehouse()
    base_month = months.previous(month_key)
    exists = ch.query("SELECT count() FROM mart_segment_month FINAL WHERE month_key = {m:UInt32}",
                      parameters={"m": base_month})
    if exists.result_rows[0][0] == 0:
        with app_db() as conn:
            run_id = approved_run_id(conn, base_month)
        if not run_id:
            raise PlanError(f"Month {base_month} has no approved payout run to build the baseline from")
        start, end = months.bounds(base_month)
        run_query(ch, "Q12", {"month_start": start, "month_end": end, "run_id": run_id})
    base = run_query(ch, "Q13", {"baseline_month_key": base_month, "month_key": month_key,
                                 "plan_ids": []})[0]
    if not base or not base[0]["total_impressions_m"]:
        raise PlanError(f"Month {month_key} has no baseline or no capacity forecast")
    return base


def tier_bands(policy: dict) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
    """psi, upper band and minimum share per established tier."""
    def per_tier(prefix: str) -> dict[str, float]:
        return {t: float(policy[f"{prefix}_{t.lower()}"]) for t in TIERS}
    return per_tier("psi"), per_tier("upper_band"), per_tier("min_share")


def baseline_with_limit(month_key: int, policy_id: str, policy_version: int) -> list[dict]:
    with app_db() as conn:
        policy = _policy(conn, policy_id, policy_version)
    base = baseline(month_key)
    inputs = _plan_inputs(base, policy, protected=[], budget_vnd=0.0)
    limit = new_share_max(inputs.last, inputs.total, inputs.psi, inputs.min_share)
    n_new = new_creator_count(month_key)
    s_new = new_share_from_dose(float(policy["d_min"]), n_new, inputs.total)
    return [r | {"s_new_max": limit, "new_creators": n_new, "s_new": s_new} for r in base]


def new_creator_count(month_key: int) -> int:
    start, _ = months.bounds(month_key)
    return int(run_query(warehouse(), "new_creators", {"month_start": start})[0][0]["new_creators"])


def _policy(conn, policy_id: str, version: int) -> dict:
    policy = conn.execute("SELECT * FROM policy WHERE policy_id = %s AND version = %s", (policy_id, version)).fetchone()
    if not policy:
        raise PlanError("Unknown policy")
    return policy


def _plan_inputs(base: list[dict], policy: dict, protected: list[tuple[str, float, float]],
                 budget_vnd: float) -> PlanInputs:
    psi, upper, min_share = tier_bands(policy)
    return PlanInputs(
        last={r["segment_code"]: float(r["last_impressions_m"]) for r in base},
        watch={r["segment_code"]: float(r["watch_s_per_impression"]) for r in base},
        pay={r["segment_code"]: float(r["pay_vnd_per_impression"]) for r in base},
        total=float(base[0]["total_impressions_m"]),
        budget=budget_vnd / MILLION,
        psi=psi, upper=upper, min_share=min_share,
        protected=protected,
    )


def _inputs(month_key: int, policy: dict) -> tuple[PlanInputs, list[dict]]:
    base = baseline(month_key)
    last = {r["segment_code"]: float(r["last_impressions_m"]) for r in base}
    with app_db() as conn:
        base_run = approved_run_id(conn, months.previous(month_key))
        reserve_in = reserve_carry_in(conn, month_key)
    start, _ = months.bounds(month_key)
    floor_ratio = float(policy["floor_ratio"])
    protected = [(r["segment_code"], r["merit_vnd"], floor_ratio * r["avg3_payout_vnd"])
                 for r in run_query(warehouse(), "exposure_protected", {"run_id": base_run, "month_start": start})[0]
                 if last.get(r["segment_code"])]
    return _plan_inputs(base, policy, protected, float(policy["distributable_vnd"]) + reserve_in), base


def create_plan(month_key: int, policy_id: str, policy_version: int, user_id: str) -> dict:
    with app_db() as conn:
        policy = _policy(conn, policy_id, policy_version)
    inputs, base = _inputs(month_key, policy)
    n_new = new_creator_count(month_key)
    s_new = new_share_from_dose(float(policy["d_min"]), n_new, inputs.total)
    s_new_max = new_share_max(inputs.last, inputs.total, inputs.psi, inputs.min_share)
    began = time.monotonic()
    solution = solve_plan(inputs.last, inputs.watch, inputs.pay, inputs.total, inputs.budget, s_new, inputs.psi,
                          inputs.upper, inputs.min_share)
    solve_ms = int((time.monotonic() - began) * 1000)
    optimal = solution.status == "OPTIMAL"
    topup = forecast_topup(solution.impressions, inputs.last, inputs.protected) if optimal else None

    with app_db() as conn:
        n = conn.execute("SELECT count(*) AS n FROM exposure_plan WHERE month_key = %s", (month_key,)).fetchone()["n"]
        plan_id = f"EXP-{month_key}-{n + 1:02d}"
        conn.execute(
            "INSERT INTO exposure_plan (plan_id, month_key, baseline_month_key, policy_id, policy_version, s_new, new_creators, "
            "total_impressions_m, s_new_max, distributable_vnd, reserve_in_vnd, solver_status, watch_time_s, "
            "forecast_topup_vnd, solve_time_ms, created_by) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (plan_id, month_key, months.previous(month_key), policy_id, policy_version, s_new, n_new, inputs.total,
             s_new_max, round(inputs.budget * MILLION), round(inputs.budget * MILLION - float(policy["distributable_vnd"])),
             solution.status,
             solution.watch_time * MILLION if optimal else None, round(topup) if optimal else None, solve_ms, user_id))
    if optimal:
        _write_segments(plan_id, inputs, solution.impressions, float(policy["floor_ratio"]))
    return {"plan_id": plan_id, "solver_status": solution.status, "impressions_m": solution.impressions,
            "watch_time_s": solution.watch_time * MILLION, "forecast_topup_vnd": topup,
            "total_impressions_m": inputs.total, "s_new": s_new, "new_creators": n_new, "s_new_max": s_new_max}


def _write_segments(plan_id: str, inputs: PlanInputs, planned: dict, floor_ratio: float) -> None:
    lower = lower_bounds(inputs.last, inputs.total, inputs.psi, inputs.min_share)
    topup = {s: forecast_topup(planned, inputs.last, [p for p in inputs.protected if p[0] == s]) for s in planned}
    rows = []
    for s, x in planned.items():
        last, w, p = inputs.last[s], inputs.watch[s], inputs.pay[s]
        rows.append([plan_id, s, _dec(last), _dec(w), _dec(p), _dec(x), _dec(x / last - 1 if last else 0),
                     s != "NEW" and x <= lower[s] + 1e-6, s != "NEW" and x >= inputs.upper[s] * last - 1e-6,
                     Decimal(f"{w * x * MILLION:.3f}"), Decimal(round(p * last * MILLION)),
                     Decimal(round(p * x * MILLION)), Decimal(round(topup[s])),
                     s == "T1" and x < floor_ratio * last])
    warehouse().insert("dss_exposure_plan_segment", rows, column_names=[
        "plan_id", "segment_code", "last_impressions_m", "watch_s_per_impression", "pay_vnd_per_impression",
        "planned_impressions_m", "change_ratio", "is_at_lower_band", "is_at_upper_band", "forecast_watch_time_s",
        "last_pay_vnd", "forecast_pay_vnd", "forecast_topup_vnd", "topup_risk"])


def _dec(value: float) -> Decimal:
    return Decimal(f"{value:.6f}")


def what_if(month_key: int, policy_id: str, policy_version: int, s_new_values: list[float],
            psi_values: list[float | None]) -> list[dict]:
    with app_db() as conn:
        policy = _policy(conn, policy_id, policy_version)
    return sweep(_inputs(month_key, policy)[0], s_new_values, psi_values)


def goal_seek_psi(month_key: int, policy_id: str, policy_version: int, s_new: float,
                  max_watch_loss: float) -> dict | None:
    with app_db() as conn:
        policy = _policy(conn, policy_id, policy_version)
    return common_psi(_inputs(month_key, policy)[0], s_new, max_watch_loss)


def psi_status(month_key: int, policy_id: str, policy_version: int, s_new: float, psi: dict[str, float]) -> dict:
    with app_db() as conn:
        policy = _policy(conn, policy_id, policy_version)
    return tier_status(_inputs(month_key, policy)[0], s_new, psi)


def budget_sensitivity(month_key: int, policy_id: str, policy_version: int, s_new: float,
                       factors: list[float]) -> list[dict]:
    """Optimal watch time when the budget B_t is scaled by each factor; budgets reported in VND."""
    with app_db() as conn:
        policy = _policy(conn, policy_id, policy_version)
    inputs = _inputs(month_key, policy)[0]
    rows = budget_sweep(inputs, s_new, [inputs.budget * f for f in factors])
    return [r | {"budget_vnd": r["budget"] * MILLION, "factor": f} for r, f in zip(rows, factors)]


def goal_seek_s_new(month_key: int, policy_id: str, policy_version: int, max_topup_vnd: float = 0.0,
                    max_watch_loss: float | None = None) -> dict | None:
    with app_db() as conn:
        policy = _policy(conn, policy_id, policy_version)
    return seek_s_new(_inputs(month_key, policy)[0], max_topup_vnd, max_watch_loss)


def approved_plan(conn, month_key: int) -> dict | None:
    return conn.execute("SELECT * FROM exposure_plan WHERE month_key = %s AND status = 'APPROVED'", (month_key,)).fetchone()


def planned_impressions(month_key: int) -> dict[str, float] | None:
    """Absolute impressions per segment of the month's approved plan, for the simulator."""
    with app_db() as conn:
        plan = approved_plan(conn, month_key)
    if not plan:
        return None
    segments = run_query(warehouse(), "Q13", {"baseline_month_key": 0, "month_key": 0,
                                              "plan_ids": [plan["plan_id"]]})[1]
    return {r["segment_code"]: float(r["planned_impressions_m"]) * MILLION for r in segments}


def plans(month_key: int) -> dict:
    with app_db() as conn:
        headers = conn.execute(
            "SELECT e.*, " + ", ".join(f"p.{band}_{t.lower()}" for band in ("psi", "upper_band", "min_share") for t in TIERS)
            + " FROM exposure_plan AS e JOIN policy AS p ON p.policy_id = e.policy_id AND p.version = e.policy_version"
            " WHERE e.month_key = %s ORDER BY e.plan_id", (month_key,)).fetchall()
    segments = run_query(warehouse(), "Q13", {"baseline_month_key": 0, "month_key": 0,
                                              "plan_ids": [h["plan_id"] for h in headers]})[1] if headers else []
    return {"plans": headers, "segments": segments}


def review(month_key: int) -> list[dict]:
    with app_db() as conn:
        plan = approved_plan(conn, month_key)
        run_id = approved_run_id(conn, month_key)
    if not plan:
        raise PlanError(f"Month {month_key} has no approved exposure plan")
    start, end = months.bounds(month_key)
    return run_query(warehouse(), "Q14", {"month_start": start, "month_end": end, "run_id": run_id,
                                          "plan_id": plan["plan_id"]})[0]
