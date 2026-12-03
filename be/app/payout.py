"""Payout runs: B1, B2 and the Pay LP (slide 7) with the audit adjustment a_i inside the budget; rerun; Finance pay."""
import time
from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from . import months
from .db import app_db, rows, run_query, source_mysql, warehouse
from .snapshot import approved_run_id, reserve_carry_in
from .modeling import PayInputs, pay_kpis, seek_budget_for_rate_cut, seek_floor_ratio
from .solver import CATEGORIES, largest_remainder, solve_pay
from .workflow import WorkflowError, log_change

SCENARIOS = ("DSS_LP", "B2_UNIFORM", "B1_KEEP_RPM")
# shortcut: the first month of data has no approved run, so last month's RPM defaults to this; replace with a policy value if needed.
FIRST_MONTH_RPM_VND = 10_000.0
PIT_RATE, PIT_THRESHOLD_VND = 0.10, 2_000_000
VIETNAM = ZoneInfo("Asia/Ho_Chi_Minh")


class RunError(Exception):
    pass


def _dec(value: float, places: int = 6) -> Decimal:
    return round(Decimal(repr(float(value))), places)


def override_policy(policy: dict, overrides: dict) -> dict:
    """The policy with trial values; B = fund x (1 - reserve) as in the policy table."""
    merged = dict(policy) | overrides
    return merged | {"distributable_vnd": round(float(merged["fund_vnd"]) * (1 - float(merged["reserve_ratio"])))}


def _load(conn, ch, snapshot_id: str, policy_id: str, policy_version: int, overrides: dict | None = None) -> dict:
    snapshot = conn.execute("SELECT * FROM input_snapshot WHERE snapshot_id = %s", (snapshot_id,)).fetchone()
    policy = conn.execute("SELECT * FROM policy WHERE policy_id = %s AND version = %s",
                          (policy_id, policy_version)).fetchone()
    if not snapshot or not policy:
        raise RunError("Unknown snapshot or policy")
    if overrides:
        policy = override_policy(policy, overrides)
    inputs, prev_rate_rows, adjustment_rows = run_query(ch, "Q3", {
        "snapshot_id": snapshot_id, "prev_run_id": approved_run_id(conn, months.previous(snapshot["month_key"])),
        "bonus_max": float(policy["bonus_max_ratio"]), "cr_low": float(policy["cr_low_ratio"]),
        "cr_high": float(policy["cr_high_ratio"]), "min_videos": policy["min_videos"],
        "floor_ratio": float(policy["floor_ratio"]),
    })
    reserve_in = reserve_carry_in(conn, snapshot["month_key"])
    return {
        "month_key": snapshot["month_key"], "policy": policy,
        "reserve_in": reserve_in, "budget": float(policy["distributable_vnd"]) + reserve_in,
        "inputs": sorted(inputs, key=lambda r: (r["creator_id"], r["category_code"])),
        "rates_prev": {c: FIRST_MONTH_RPM_VND for c in CATEGORIES} | {
            r["category_code"]: float(r["rpm_prev_vnd"]) for r in prev_rate_rows},
        "adjustments": {r["creator_id"]: int(r["audit_adjustment_vnd"]) for r in adjustment_rows},
        "creators": sorted(run_query(ch, "creator_month", {"snapshot_id": snapshot_id})[0], key=lambda r: r["creator_id"]),
    }


def _lp_views(data: dict) -> tuple[dict[str, float], dict[str, tuple[dict[str, float], float, float]]]:
    """V_c over eligible creators, and (views per category, F_i, a_i) per protected creator."""
    views: dict[str, float] = {}
    protected: dict[str, tuple[dict[str, float], float, float]] = {}
    for r in data["inputs"]:
        if not r["is_eligible"]:
            continue
        v = r["weighted_qviews_k"] * 1000
        views[r["category_code"]] = views.get(r["category_code"], 0.0) + v
        if r["is_protected"]:
            own, _, _ = protected.setdefault(r["creator_id"], ({}, float(r["floor_vnd"]),
                                                               data["adjustments"].get(r["creator_id"], 0)))
            own[r["category_code"]] = v
    return views, protected


def _solve(scenario: str, data: dict) -> dict:
    """Every creator of the snapshot receives a_i, eligible or not, so all a_i count inside B and the file sums to B."""
    policy, rates_prev = data["policy"], data["rates_prev"]
    budget = data["budget"]
    adjustment_total = sum(data["adjustments"].values())
    views, protected = _lp_views(data)

    if scenario == "B1_KEEP_RPM":
        return {"status": "NOT_APPLICABLE", "rates": dict(rates_prev), "topups": {}}
    if scenario == "B2_UNIFORM":
        merit_at_prev = sum(rates_prev[c] * v / 1000 for c, v in views.items())
        factor = (budget - adjustment_total) / merit_at_prev if merit_at_prev else 1.0
        return {"status": "NOT_APPLICABLE", "rates": {c: q * factor for c, q in rates_prev.items()}, "topups": {},
                "budget_bound": True}
    lp = solve_pay(views, protected, adjustment_total, rates_prev, budget, policy["category_rules"],
                   float(policy["rpm_min_vnd"]), float(policy["topup_tolerance"]))
    return {"status": lp.status, "rates": lp.rates, "topups": lp.topups, "stage1_topup": lp.topup_best,
            "max_rpm_change": lp.delta, "budget_bound": True}


def _pay_amounts(data: dict, solution: dict) -> dict:
    """pay_i = merit + u_i + a_i rounded to the VND; budget-bound scenarios sum to round(B) exactly (slide 26)."""
    rates, topups, adjustments = solution["rates"], solution["topups"], data["adjustments"]
    merit, floor = {}, {}
    for r in data["inputs"]:
        if r["is_eligible"]:
            merit[r["creator_id"]] = merit.get(r["creator_id"], 0.0) + rates.get(r["category_code"], 0.0) * r["weighted_qviews_k"]
        if r["is_protected"] and r["is_eligible"]:
            floor[r["creator_id"]] = float(r["floor_vnd"])
    exact = {}
    for c in data["creators"]:
        cid = c["creator_id"]
        pay = merit.get(cid, 0.0) + topups.get(cid, 0.0) + adjustments.get(cid, 0)
        # LP solutions sit on the floor up to solver precision; rounding down would read as a floor violation.
        exact[cid] = floor[cid] if cid in floor and floor[cid] - 0.01 < pay < floor[cid] else pay
    target = round(data["budget"]) if solution.get("budget_bound") else round(sum(exact.values()))
    return {"merit": merit, "floor": floor, "pay": largest_remainder(exact, target)}


def create_runs(snapshot_id: str, policy_id: str, policy_version: int, user_id: str) -> list[str]:
    ch = warehouse()
    with app_db() as conn:
        data = _load(conn, ch, snapshot_id, policy_id, policy_version)
        _check_floors_within_budget(data)
        month_key = data["month_key"]
        adjustment_total = sum(data["adjustments"].values())
        run_ids = []
        for scenario in SCENARIOS:
            began = time.monotonic()
            run_id = _next_run_id(conn, month_key)
            solution = _solve(scenario, data)
            conn.execute(
                "INSERT INTO payout_run (run_id, snapshot_id, month_key, policy_id, policy_version, scenario, "
                "solver_status, stage1_topup_vnd, stage2_max_rpm_change, adjustment_total_vnd, budget_vnd, reserve_in_vnd, "
                "solve_time_ms, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (run_id, snapshot_id, month_key, policy_id, policy_version, scenario, solution["status"],
                 solution.get("stage1_topup"), solution.get("max_rpm_change"), adjustment_total,
                 round(data["budget"]), round(data["reserve_in"]),
                 int((time.monotonic() - began) * 1000), user_id))
            if solution["status"] != "INFEASIBLE":
                _write_results(ch, run_id, data, solution)
                rules = data["policy"]["category_rules"]
                run_query(ch, "Q4", {"run_id": run_id, "distributable_vnd": data["budget"],
                                     "rule_category": [r["category"] for r in rules],
                                     "rule_reference": [r["reference"] for r in rules],
                                     "rule_ratio": [float(r["ratio"]) for r in rules]})
            run_ids.append(run_id)
    return run_ids


def _check_floors_within_budget(data: dict) -> None:
    floors = {r["creator_id"]: float(r["floor_vnd"]) for r in data["inputs"] if r["is_protected"] and r["is_eligible"]}
    if sum(floors.values()) > data["budget"]:
        raise RunError(f"The floors of the {len(floors)} protected creators add up to {sum(floors.values()):,.0f} VND, "
                       f"more than the budget of {data['budget']:,.0f} VND. Lower the floor ratio or raise the fund.")


def _next_run_id(conn, month_key: int) -> str:
    n = conn.execute("SELECT count(*) AS n FROM payout_run WHERE month_key = %s", (month_key,)).fetchone()["n"]
    return f"RUN-{month_key}-{n + 1:03d}"


def _write_results(ch, run_id: str, data: dict, solution: dict) -> None:
    rates, rates_prev = solution["rates"], data["rates_prev"]
    amounts = _pay_amounts(data, solution)
    category_rows = []
    weighted_by_category, paid_by_category = {}, {}
    for r in data["inputs"]:
        w = r["weighted_qviews_k"] if r["is_eligible"] else 0.0
        weighted_by_category[r["category_code"]] = weighted_by_category.get(r["category_code"], 0.0) + w
        if w > 0:
            paid_by_category[r["category_code"]] = paid_by_category.get(r["category_code"], 0) + 1
        category_rows.append([run_id, r["creator_id"], r["category_code"], _dec(r["engagement_bonus_ratio"]),
                              _dec(w, 7), _dec(rates.get(r["category_code"], 0.0) * w)])
    eligible = {r["creator_id"]: bool(r["is_eligible"]) for r in data["inputs"]}

    payout_rows = []
    for c in data["creators"]:
        cid = c["creator_id"]
        topup = solution["topups"].get(cid, 0.0)
        pay = amounts["pay"][cid]
        carry_in = int(c["carry_in_vnd"] or 0)
        net = pay + carry_in
        prev = c["payout_prev_vnd"]
        floor = amounts["floor"].get(cid)
        payout_rows.append([
            run_id, data["month_key"], cid, c["tier_at_start"], c["dominant_category_code"], eligible.get(cid, False),
            floor is not None, _dec(floor, 0) if floor is not None else None, _dec(amounts["merit"].get(cid, 0.0)),
            _dec(topup), Decimal(pay), Decimal(data["adjustments"].get(cid, 0)), Decimal(carry_in),
            Decimal(max(net, 0)), Decimal(min(net, 0)),
            prev, _dec(min(pay / float(prev) - 1, 999.0)) if prev and prev > 0 else None,
            "FLOOR_T1" if topup > 0 else "",
        ])

    ch.insert("dss_run_category_rpm", [
        [run_id, c, _dec(rates.get(c, 0.0), 4), _dec(rates_prev.get(c, 0.0), 4), _dec(weighted_by_category.get(c, 0.0), 7),
         _dec(rates.get(c, 0.0) * weighted_by_category.get(c, 0.0)), paid_by_category.get(c, 0)] for c in CATEGORIES],
        column_names=["run_id", "category_code", "rpm_vnd", "rpm_prev_vnd", "weighted_qviews_k", "merit_vnd_exact",
                      "creators_paid"])
    ch.insert("dss_run_creator_category", category_rows,
              column_names=["run_id", "creator_id", "category_code", "engagement_bonus_ratio", "weighted_qviews_k",
                            "merit_vnd_exact"])
    ch.insert("dss_run_creator_payout", payout_rows,
              column_names=["run_id", "month_key", "creator_id", "tier_at_start", "dominant_category_code",
                            "is_eligible", "is_protected", "floor_vnd", "merit_vnd_exact", "topup_vnd_exact",
                            "payout_gross_vnd", "audit_adjustment_vnd", "carry_in_vnd", "payout_net_vnd",
                            "carry_out_vnd", "payout_prev_vnd", "change_ratio", "topup_reason"])


def rerun(run_id: str) -> dict:
    """Solve the run again from its stored snapshot and policy, without saving, and compare pay per creator."""
    ch = warehouse()
    with app_db() as conn:
        run = conn.execute("SELECT * FROM payout_run WHERE run_id = %s", (run_id,)).fetchone()
        if not run:
            raise RunError("Unknown run")
        data = _load(conn, ch, run["snapshot_id"], run["policy_id"], run["policy_version"])
    solution = _solve(run["scenario"], data)
    if solution["status"] == "INFEASIBLE":
        return {"run_id": run_id, "matches": run["solver_status"] == "INFEASIBLE", "creators": 0, "max_diff_vnd": 0}
    fresh = _pay_amounts(data, solution)["pay"]
    stored = {r["creator_id"]: int(r["payout_gross_vnd"]) for r in rows(
        ch, "SELECT creator_id, payout_gross_vnd FROM dss_run_creator_payout WHERE run_id = {run_id:String}",
        {"run_id": run_id})}
    diffs = [abs(fresh.get(cid, 0) - stored.get(cid, 0)) for cid in fresh.keys() | stored.keys()]
    max_diff = max(diffs, default=0)
    return {"run_id": run_id, "matches": max_diff == 0 and fresh.keys() == stored.keys(), "creators": len(fresh),
            "max_diff_vnd": max_diff}


def trial(snapshot_id: str, policy_id: str, policy_version: int, overrides: dict) -> dict:
    """The Pay LP on a snapshot with a policy whose Pay fields are overridden; nothing is stored."""
    with app_db() as conn:
        data = _load(conn, warehouse(), snapshot_id, policy_id, policy_version, overrides)
    result = {"budget_vnd": round(data["budget"]), "reserve_in_vnd": round(data["reserve_in"]), "solver_status": None,
              "error": None, "kpis": None, "rates": []}
    try:
        _check_floors_within_budget(data)
    except RunError as exc:
        return result | {"error": str(exc)}
    solution = _solve("DSS_LP", data)
    if solution["status"] == "INFEASIBLE":
        return result | {"solver_status": solution["status"],
                         "error": "No rates satisfy the floors, the priority rules and the lowest rate within the budget."}
    amounts = _pay_amounts(data, solution)
    rates = {c: round(solution["rates"].get(c, 0.0), 4) for c in CATEGORIES}
    rates_prev = {c: round(data["rates_prev"].get(c, 0.0), 4) for c in CATEGORIES}
    topups = {c["creator_id"]: solution["topups"].get(c["creator_id"], 0.0) for c in data["creators"]}
    kpis = pay_kpis(amounts["pay"], amounts["floor"], topups, rates, rates_prev, data["budget"],
                    data["policy"]["category_rules"])
    return result | {"solver_status": solution["status"], "kpis": kpis,
                     "rates": [{"category": c, "last_month_rpm": rates_prev[c], "trial_rpm": rates[c]} for c in CATEGORIES]}


def _pay_inputs(run_id: str) -> PayInputs:
    with app_db() as conn:
        run = conn.execute("SELECT * FROM payout_run WHERE run_id = %s", (run_id,)).fetchone()
        if not run:
            raise RunError("Unknown run")
        data = _load(conn, warehouse(), run["snapshot_id"], run["policy_id"], run["policy_version"])
    policy = data["policy"]
    if float(policy["floor_ratio"]) <= 0:
        raise RunError("The policy has no floor to adjust")
    views, protected = _lp_views(data)
    return PayInputs(views=views, protected=protected, adjustment_total=sum(data["adjustments"].values()),
                     rates_prev=data["rates_prev"], budget=data["budget"], floor_ratio=float(policy["floor_ratio"]),
                     category_rules=policy["category_rules"], rate_min=float(policy["rpm_min_vnd"]),
                     topup_tolerance=float(policy["topup_tolerance"]))


def goal_seek_floor(run_id: str, max_topup_vnd: float) -> dict | None:
    """Largest floor ratio whose top-up stays within the limit, on the run's snapshot and policy."""
    inputs = _pay_inputs(run_id)
    answer = seek_floor_ratio(inputs, max_topup_vnd)
    return answer and answer | {"current_floor_ratio": inputs.floor_ratio}


def goal_seek_fund(run_id: str, max_rate_cut: float) -> dict | None:
    """Smallest budget for which no category rate falls by more than max_rate_cut, on the run's snapshot and policy."""
    inputs = _pay_inputs(run_id)
    answer = seek_budget_for_rate_cut(inputs, max_rate_cut)
    return answer and answer | {"current_budget_vnd": inputs.budget}


def pay(run_id: str, user_id: str) -> dict:
    """Finance pays an approved run: S5 creator_payout rows for the month (PIT withheld at 10% on payments of
    2,000,000 VND or more), then the run moves to PAID."""
    ch = warehouse()
    with app_db() as conn:
        user = conn.execute("SELECT * FROM app_user WHERE user_id = %s", (user_id,)).fetchone()
        run = conn.execute("SELECT * FROM payout_run WHERE run_id = %s FOR UPDATE", (run_id,)).fetchone()
        if not user or not run:
            raise WorkflowError(404, "Unknown user or run")
        if user["role"] != "FINANCE":
            raise WorkflowError(403, "Only Finance pays creators")
        if run["status"] != "APPROVED":
            raise WorkflowError(409, f"Only an approved run can be paid (status is {run['status']})")
        start, _ = months.bounds(run["month_key"])
        paid_at = (months.default_tau(run["month_key"]) + timedelta(days=1)).astimezone(VIETNAM).replace(tzinfo=None)
        payslips = rows(ch, "SELECT creator_id, payout_gross_vnd, round(topup_vnd_exact) AS topup_vnd, "
                            "audit_adjustment_vnd, payout_net_vnd FROM dss_run_creator_payout "
                            "WHERE run_id = {run_id:String} AND (payout_gross_vnd != 0 OR payout_net_vnd != 0)",
                        {"run_id": run_id})
        period = f"{start:%Y-%m}"
        records = []
        for p in payslips:
            net = int(p["payout_net_vnd"])
            pit = round(PIT_RATE * net) if net >= PIT_THRESHOLD_VND else 0
            records.append((period, p["creator_id"], int(p["payout_gross_vnd"]), int(p["topup_vnd"]),
                            int(p["audit_adjustment_vnd"]), pit, net - pit, f"{paid_at:%d/%m/%Y}", "PAID", run_id, paid_at))
        with source_mysql("finance") as mysql, mysql.cursor() as cur:
            cur.execute("DELETE FROM creator_payout WHERE period = %s", (period,))
            cur.executemany("INSERT INTO creator_payout (period, creator_code, gross_amount, topup_amount, "
                            "adjustment_amount, pit_withheld, net_amount, payment_date, payment_status, dss_run_ref, "
                            "updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", records)
        conn.execute("UPDATE payout_run SET status = 'PAID', paid_by = %s, paid_at = now() WHERE run_id = %s",
                     (user_id, run_id))
        log_change(conn, "PAYOUT_RUN", run_id, run["status"], "PAID", user_id, f"{len(records)} payslips")
    return {"run_id": run_id, "status": "PAID", "payslips": len(records), "period": period}
