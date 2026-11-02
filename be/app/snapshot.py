"""Monthly input snapshot: build the payout marts (Q1, Q2) and run the data-quality gate (Q9)."""
import json
from datetime import datetime

from . import months
from .db import app_db, rows, run_query, warehouse


def approved_run_id(conn, month_key: int) -> str:
    row = conn.execute("SELECT run_id FROM payout_run WHERE month_key = %s AND status = 'APPROVED'",
                       (month_key,)).fetchone()
    return row["run_id"] if row else ""


def create_snapshot(month_key: int, user_id: str, tau: datetime | None = None) -> dict:
    start, end = months.bounds(month_key)
    tau = tau or months.default_tau(month_key)
    prev = months.previous(month_key)
    ch = warehouse()
    with app_db() as conn:
        count = conn.execute("SELECT count(*) AS n FROM input_snapshot WHERE month_key = %s", (month_key,)).fetchone()["n"]
        snapshot_id = f"SNAP-{month_key}-{count + 1:02d}"
        params = {"month_start": start, "month_end": end, "tau": tau, "snapshot_id": snapshot_id,
                  "prev_month_key": prev, "prev_run_id": approved_run_id(conn, prev)}
        run_query(ch, "Q1", params)
        run_query(ch, "Q2", params)
        checks_from = ch.query("SELECT now64(3)").result_rows[0][0]
        run_query(ch, "Q9", params)
        report = rows(ch, "SELECT check_id, check_name, target_table, metric_value, threshold, status "
                          "FROM mart_dq_result WHERE checked_at >= {since:DateTime64(3)} ORDER BY check_id",
                      {"since": checks_from})
        passed = all(r["status"] != "FAIL" for r in report)
        conn.execute("INSERT INTO input_snapshot (snapshot_id, month_key, audit_as_of, dq_passed, dq_report, created_by) "
                     "VALUES (%s, %s, %s, %s, %s, %s)",
                     (snapshot_id, month_key, tau, passed, json.dumps(report, default=float), user_id))
    return {"snapshot_id": snapshot_id, "month_key": month_key, "audit_as_of": tau, "dq_passed": passed, "dq_report": report}
