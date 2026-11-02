"""Reset both databases, generate mock data and replay the approved history.

    python -m app.bootstrap --creators 2000 --start 2026-01 --months 6 --history 5
"""
import argparse
from datetime import date

from . import months
from .db import CH_DATABASE, SCHEMA_DIR, app_db, run_query, statements, warehouse
from .exposure import baseline
from .payout import create_runs
from .snapshot import create_snapshot
from .workflow import change_status

USERS = [
    ("analyst", "Lan (DSS analyst)", "ANALYST"),
    ("head", "Minh (Head of Creator Ecosystem)", "HEAD_OF_ECOSYSTEM"),
    ("finance", "Hoa (Finance Controller)", "FINANCE_CONTROLLER"),
]
DEFAULT_POLICY = dict(fund_vnd=5_000_000_000, reserve_ratio=0.04, floor_ratio=0.9, min_videos=8, edu_multiplier=1.2,
                      rpm_min_vnd=5_000, bonus_max_ratio=0.2, cr_low_ratio=0.3, cr_high_ratio=0.7, topup_tolerance=0.01)


def reset_schemas() -> None:
    admin = warehouse(database=None)
    admin.command(f"DROP DATABASE IF EXISTS {CH_DATABASE}")
    admin.command(f"CREATE DATABASE {CH_DATABASE}")
    ch = warehouse()
    for sql in statements((SCHEMA_DIR / "dw-schema-ddl.sql").read_text(encoding="utf-8")):
        ch.command(sql)
    with app_db() as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
        conn.execute((SCHEMA_DIR / "dss-app-schema.sql").read_text(encoding="utf-8"))
        conn.cursor().executemany("INSERT INTO app_user VALUES (%s, %s, %s)", USERS)


def create_policy(month_key: int, user_id: str = "analyst", **overrides) -> tuple[str, int]:
    values = DEFAULT_POLICY | overrides
    policy_id = f"POL-{month_key}"
    with app_db() as conn:
        version = conn.execute("SELECT coalesce(max(version), 0) + 1 AS v FROM payout_policy WHERE policy_id = %s",
                               (policy_id,)).fetchone()["v"]
        columns = ", ".join(values)
        conn.execute(f"INSERT INTO payout_policy (policy_id, version, month_key, name, {columns}, created_by) "
                     f"VALUES (%s, %s, %s, %s, {', '.join(['%s'] * len(values))}, %s)",
                     (policy_id, version, month_key, f"Policy {month_key} v{version}", *values.values(), user_id))
    return policy_id, version


def replay_month(month_key: int) -> str:
    snapshot = create_snapshot(month_key, "analyst")
    policy_id, version = create_policy(month_key)
    run_ids = create_runs(snapshot["snapshot_id"], policy_id, version, "analyst")
    dss_run = run_ids[0]
    change_status("PAYOUT_RUN", dss_run, "submit", "analyst")
    change_status("PAYOUT_RUN", dss_run, "approve", "head", "Replayed history")
    run_query(warehouse(), "finance_sim", {"run_id": dss_run})
    return dss_run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--creators", type=int, default=2000)
    parser.add_argument("--start", default="2026-01", help="first month, YYYY-MM")
    parser.add_argument("--months", type=int, default=6)
    parser.add_argument("--history", type=int, default=5, help="months replayed and approved; the rest stay open")
    args = parser.parse_args()
    start = date.fromisoformat(f"{args.start}-01")

    print("Resetting schemas")
    reset_schemas()
    print(f"Generating {args.creators} creators x {args.months} months")
    run_query(warehouse(), "generate", {"creators": args.creators, "start": start, "months": args.months})

    month_keys = []
    current = start
    for _ in range(args.months):
        month_keys.append(current.year * 100 + current.month)
        current = months.next_start(current)
    for month_key in month_keys[:args.history]:
        print(f"Replaying {month_key}: approved {replay_month(month_key)}")
        baseline(months.following(month_key), tenure_days=90, psi=0.8)
    for month_key in month_keys[args.history:]:
        create_policy(month_key)
    print("Done. Open months:", month_keys[args.history:])


if __name__ == "__main__":
    main()
