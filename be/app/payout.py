"""Payout runs: B1, B2 and the two-stage LP (spec v2 section 5), written to both databases."""
import time
from decimal import Decimal

from . import months
from .db import app_db, run_query, warehouse
from .snapshot import approved_run_id
from .solver import CATEGORIES, largest_remainder, solve_payout

SCENARIOS = ("DSS_LP", "B2_UNIFORM", "B1_KEEP_RPM")
# shortcut: the first month of data has no approved run, so last month's RPM defaults to this; replace with a policy value if needed.
FIRST_MONTH_RPM_VND = 10_000.0


class RunError(Exception):
    pass


def _dec(value: float, places: int = 6) -> Decimal:
    return round(Decimal(repr(float(value))), places)


def create_runs(snapshot_id: str, policy_id: str, policy_version: int, user_id: str) -> list[str]:
    ch = warehouse()
    with app_db() as conn:
        snapshot = conn.execute("SELECT * FROM input_snapshot WHERE snapshot_id = %s", (snapshot_id,)).fetchone()
        policy = conn.execute("SELECT * FROM payout_policy WHERE policy_id = %s AND version = %s",
                              (policy_id, policy_version)).fetchone()
        if not snapshot or not policy:
            raise RunError("Unknown snapshot or policy")
        month_key = snapshot["month_key"]
        start, _ = months.bounds(month_key)
        prev_run_id = approved_run_id(conn, months.previous(month_key))

        inputs, prev_rpm_rows = run_query(ch, "Q3", {
            "snapshot_id": snapshot_id, "prev_run_id": prev_run_id,
            "bonus_max": float(policy["bonus_max_ratio"]), "cr_low": float(policy["cr_low_ratio"]),
            "cr_high": float(policy["cr_high_ratio"]), "min_videos": policy["min_videos"],
            "floor_ratio": float(policy["floor_ratio"]),
        })
        rpm_prev = {c: FIRST_MONTH_RPM_VND for c in CATEGORIES} | {
            r["category_code"]: float(r["rpm_prev_vnd"]) for r in prev_rpm_rows}
        creators = run_query(ch, "creator_month", {"snapshot_id": snapshot_id})[0]
        adjustments = {r["creator_id"]: int(r["audit_adjustment_vnd"])
                       for r in run_query(ch, "Q8", {"month_start": start, "tau": snapshot["audit_as_of"]})[0]}

        run_ids = []
        for scenario in SCENARIOS:
            began = time.monotonic()
            run_id = _next_run_id(conn, month_key)
            solution = _solve(scenario, inputs, rpm_prev, policy)
            conn.execute(
                "INSERT INTO payout_run (run_id, snapshot_id, month_key, policy_id, policy_version, scenario, "
                "solver_status, stage1_topup_vnd, stage2_max_rpm_change, solve_time_ms, created_by) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (run_id, snapshot_id, month_key, policy_id, policy_version, scenario, solution["status"],
                 solution.get("stage1_topup"), solution.get("max_rpm_change"),
                 int((time.monotonic() - began) * 1000), user_id))
            if solution["status"] != "INFEASIBLE":
                _write_results(ch, run_id, month_key, scenario, inputs, creators, adjustments, rpm_prev,
                               solution, float(policy["distributable_vnd"]))
                run_query(ch, "Q4", {"run_id": run_id, "distributable_vnd": float(policy["distributable_vnd"])})
            run_ids.append(run_id)
    return run_ids


def _next_run_id(conn, month_key: int) -> str:
    n = conn.execute("SELECT count(*) AS n FROM payout_run WHERE month_key = %s", (month_key,)).fetchone()["n"]
    return f"RUN-{month_key}-{n + 1:03d}"


def _solve(scenario: str, inputs: list[dict], rpm_prev: dict, policy: dict) -> dict:
    weighted = {}
    protected = {}
    for r in inputs:
        if not r["is_eligible"]:
            continue
        weighted[r["category_code"]] = weighted.get(r["category_code"], 0.0) + r["weighted_qviews_k"]
        if r["is_protected"]:
            views, _ = protected.setdefault(r["creator_id"], ({}, float(r["floor_vnd"])))
            views[r["category_code"]] = r["weighted_qviews_k"]
    distributable = float(policy["distributable_vnd"])

    if scenario == "B1_KEEP_RPM":
        return {"status": "NOT_APPLICABLE", "rpm": dict(rpm_prev), "topup": {}}
    if scenario == "B2_UNIFORM":
        cost = sum(rpm_prev[c] * w for c, w in weighted.items())
        factor = distributable / cost if cost else 1.0
        return {"status": "NOT_APPLICABLE", "rpm": {c: v * factor for c, v in rpm_prev.items()}, "topup": {},
                "budget_bound": True}
    lp = solve_payout(weighted, protected, rpm_prev, distributable, float(policy["edu_multiplier"]),
                      float(policy["rpm_min_vnd"]), float(policy["topup_tolerance"]))
    return {"status": lp.status, "rpm": lp.rpm, "topup": lp.topup, "stage1_topup": lp.stage1_topup,
            "max_rpm_change": lp.max_rpm_change, "budget_bound": True}


def _write_results(ch, run_id, month_key, scenario, inputs, creators, adjustments, rpm_prev, solution, distributable):
    rpm = solution["rpm"]
    merit = {}
    category_rows = []
    weighted_by_category, paid_by_category = {}, {}
    for r in inputs:
        w = r["weighted_qviews_k"] if r["is_eligible"] else 0.0
        m = rpm.get(r["category_code"], 0.0) * w
        merit[r["creator_id"]] = merit.get(r["creator_id"], 0.0) + m
        weighted_by_category[r["category_code"]] = weighted_by_category.get(r["category_code"], 0.0) + w
        if w > 0:
            paid_by_category[r["category_code"]] = paid_by_category.get(r["category_code"], 0) + 1
        category_rows.append([run_id, r["creator_id"], r["category_code"], _dec(r["engagement_bonus_ratio"]),
                              _dec(w, 7), _dec(m)])
    eligible = {r["creator_id"]: (bool(r["is_eligible"]), bool(r["is_protected"]), r["floor_vnd"]) for r in inputs}

    exact = {cid: merit.get(cid, 0.0) + solution["topup"].get(cid, 0.0) for cid in (c["creator_id"] for c in creators)}
    target = round(distributable) if solution.get("budget_bound") else round(sum(exact.values()))
    gross = dict.fromkeys(exact, 0) | largest_remainder({k: v for k, v in exact.items() if v > 0}, target)

    payout_rows = []
    for c in creators:
        cid = c["creator_id"]
        is_eligible, is_protected, floor = eligible.get(cid, (False, False, None))
        topup = solution["topup"].get(cid, 0.0)
        adjustment = adjustments.get(cid, 0)
        carry_in = int(c["carry_in_vnd"] or 0)
        net = gross[cid] + adjustment + carry_in
        prev = c["payout_prev_vnd"]
        payout_rows.append([
            run_id, month_key, cid, c["tier_at_start"], c["dominant_category_code"], is_eligible, is_protected,
            _dec(floor, 0) if floor is not None else None, _dec(merit.get(cid, 0.0)), _dec(topup),
            Decimal(gross[cid]), Decimal(adjustment), Decimal(carry_in), Decimal(max(net, 0)), Decimal(min(net, 0)),
            prev, _dec(min(gross[cid] / float(prev) - 1, 999.0)) if prev and prev > 0 else None,
            "FLOOR_T1" if topup > 0 else "",
        ])

    ch.insert("dss_run_category_rpm", [
        [run_id, c, _dec(rpm.get(c, 0.0), 4), _dec(rpm_prev.get(c, 0.0), 4), _dec(weighted_by_category.get(c, 0.0), 7),
         _dec(rpm.get(c, 0.0) * weighted_by_category.get(c, 0.0)), paid_by_category.get(c, 0)] for c in CATEGORIES],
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
