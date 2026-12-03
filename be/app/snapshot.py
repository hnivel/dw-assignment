"""Monthly input snapshot: build the payout marts (Q1, Q2 with the frozen a_i) and run the six-check gate (Q9)."""
import json
from datetime import datetime

from . import months
from .db import app_db, rows, run_query, warehouse


# Checks 1 to 6 of the quality gate, in the order of the report and the user interface.
CHECK_ORDER = ["DQ_NO_CREATOR", "DQ_LAYERS", "DQ_UNMAPPED", "DQ_BUDGET", "DQ_PENDING", "DQ_RUN_DUPLICATE"]


def approved_run_id(conn, month_key: int) -> str:
    row = conn.execute("SELECT run_id FROM payout_run WHERE month_key = %s AND status IN ('APPROVED', 'PAID')",
                       (month_key,)).fetchone()
    return row["run_id"] if row else ""


def reserve_carry_in(conn, month_key: int) -> float:
    """Reserve held back from last month's fund (rho x fund of the policy of its approved run); 0 without one."""
    row = conn.execute("SELECT p.fund_vnd * p.reserve_ratio AS reserve FROM payout_run AS r "
                       "JOIN policy AS p ON p.policy_id = r.policy_id AND p.version = r.policy_version "
                       "WHERE r.month_key = %s AND r.status IN ('APPROVED', 'PAID')",
                       (months.previous(month_key),)).fetchone()
    return float(row["reserve"]) if row else 0.0


def create_snapshot(month_key: int, user_id: str, tau: datetime | None = None) -> dict:
    start, end = months.bounds(month_key)
    tau = tau or months.default_tau(month_key)
    prev = months.previous(month_key)
    ch = warehouse()
    with app_db() as conn:
        count = conn.execute("SELECT count(*) AS n FROM input_snapshot WHERE month_key = %s", (month_key,)).fetchone()["n"]
        snapshot_id = f"SNAP-{month_key}-{count + 1:02d}"
        rules = conn.execute("SELECT * FROM dq_rule_set ORDER BY version DESC LIMIT 1").fetchone()
        params = {"month_start": start, "month_end": end, "tau": tau, "snapshot_id": snapshot_id,
                  "prev_month_key": prev, "prev_run_id": approved_run_id(conn, prev),
                  "unmapped_max": float(rules["unmapped_max_share"]), "reserve_max": float(rules["reserve_max_ratio"]),
                  "fund_change_max": float(rules["fund_change_max_ratio"]),
                  "pending_max": float(rules["pending_max_share"])}
        for name in ("Q1", "Q2", "Q9"):
            run_query(ch, name, params)
        report = rows(ch, "SELECT check_id, check_name, target_table, metric_value, threshold, status, details "
                          "FROM mart_dq_result WHERE snapshot_id = {snapshot_id:String} "
                          "ORDER BY indexOf({check_order:Array(String)}, check_id)", params | {"check_order": CHECK_ORDER})
        passed = all(r["status"] != "FAIL" for r in report)
        conn.execute("INSERT INTO input_snapshot (snapshot_id, month_key, audit_as_of, dq_passed, dq_report, "
                     "dq_rule_version, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                     (snapshot_id, month_key, tau, passed, json.dumps(report, default=float), rules["version"], user_id))
    return {"snapshot_id": snapshot_id, "month_key": month_key, "audit_as_of": tau, "dq_passed": passed,
            "dq_report": report, "dq_rule_version": rules["version"]}
