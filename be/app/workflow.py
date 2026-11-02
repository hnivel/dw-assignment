"""Status changes of payout runs and exposure plans, with role rules (spec v2 section 2.3)."""
import psycopg

from . import months
from .db import app_db, run_query, warehouse

TABLES = {"PAYOUT_RUN": ("payout_run", "run_id"), "EXPOSURE_PLAN": ("exposure_plan", "plan_id")}
APPROVER = "HEAD_OF_ECOSYSTEM"
REJECTERS = {"HEAD_OF_ECOSYSTEM", "FINANCE_CONTROLLER"}


class WorkflowError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def change_status(object_type: str, object_id: str, action: str, user_id: str, comment: str = "") -> dict:
    table, key = TABLES[object_type]
    with app_db() as conn:
        user = conn.execute("SELECT * FROM app_user WHERE user_id = %s", (user_id,)).fetchone()
        item = conn.execute(f"SELECT * FROM {table} WHERE {key} = %s FOR UPDATE", (object_id,)).fetchone()
        if not user or not item:
            raise WorkflowError(404, "Unknown user or object")
        new_status = _check(object_type, action, item, user, conn)
        try:
            conn.execute(f"UPDATE {table} SET status = %s, decided_by = %s, decided_at = now() WHERE {key} = %s"
                         if action in ("approve", "reject") else
                         f"UPDATE {table} SET status = %s WHERE {key} = %s",
                         (new_status, user_id, object_id) if action in ("approve", "reject") else (new_status, object_id))
        except psycopg.errors.UniqueViolation:
            raise WorkflowError(409, "This month already has an approved one")
        conn.execute("INSERT INTO decision_log (object_type, object_id, from_status, to_status, user_id, comment) "
                     "VALUES (%s, %s, %s, %s, %s, %s)", (object_type, object_id, item["status"], new_status, user_id, comment))
        if object_type == "PAYOUT_RUN" and new_status == "APPROVED":
            write_ledger(conn, item)
    return {key: object_id, "status": new_status}


def _check(object_type, action, item, user, conn) -> str:
    status = item["status"]
    if action == "submit":
        if status != "DRAFT" or user["user_id"] != item["created_by"]:
            raise WorkflowError(409, "Only the creator can submit a draft")
        return "SUBMITTED"
    if status != "SUBMITTED":
        raise WorkflowError(409, f"Only submitted items can be decided (status is {status})")
    if user["user_id"] == item["created_by"]:
        raise WorkflowError(403, "The creator cannot decide on their own item")
    if action == "reject":
        if user["role"] not in REJECTERS:
            raise WorkflowError(403, "Only the Head of Creator Ecosystem or Finance can reject")
        return "REJECTED"
    if action != "approve":
        raise WorkflowError(400, f"Unknown action {action}")
    if user["role"] != APPROVER:
        raise WorkflowError(403, "Only the Head of Creator Ecosystem can approve")
    if item.get("solver_status") == "INFEASIBLE":
        raise WorkflowError(409, "An infeasible result cannot be approved")
    if object_type == "PAYOUT_RUN":
        snapshot = conn.execute("SELECT dq_passed FROM input_snapshot WHERE snapshot_id = %s", (item["snapshot_id"],)).fetchone()
        if not snapshot["dq_passed"]:
            raise WorkflowError(409, "The snapshot failed the data-quality gate")
    return "APPROVED"


def write_ledger(conn, run: dict) -> None:
    start, end = months.bounds(run["month_key"])
    tau = conn.execute("SELECT audit_as_of FROM input_snapshot WHERE snapshot_id = %s", (run["snapshot_id"],)).fetchone()
    run_query(warehouse(), "ledger", {"run_id": run["run_id"], "month_start": start, "month_end": end,
                                      "tau": tau["audit_as_of"]})
