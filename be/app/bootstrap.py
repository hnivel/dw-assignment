"""Reset every database, seed the simulated world and replay the monthly cycle (Plan, Recommender, Pay) month by month.

    python -m app.bootstrap --creators 2000 --start 2026-01 --months 6 --history 5

The first month has no plan (organic traffic). Each later replayed month: plan from the policy, approve, simulate the
month with the plan, ETL, snapshot, payout runs, approve, Finance pays; a month whose plan is infeasible runs on
organic traffic. The open months get a policy only.
"""
import argparse
from datetime import date

from psycopg.types.json import Jsonb

from . import etl, months, world
from .db import CH_DATABASE, SCHEMA_DIR, app_db, run_query, statements, warehouse
from .exposure import baseline_with_limit, create_plan, planned_impressions
from .payout import create_runs, pay
from .snapshot import create_snapshot
from .workflow import change_status

USERS = [
    ("analyst", "Lan (Analyst)", "ANALYST"),
    ("approver", "Minh (Approver)", "APPROVER"),
    ("finance", "Hoa (Finance)", "FINANCE"),
]
DEFAULT_POLICY = dict(fund_vnd=5_000_000_000, reserve_ratio=0.04, floor_ratio=0.9, min_videos=8,
                      category_rules=[{"category": "EDU", "reference": "GENERAL", "ratio": 1.2}],
                      rpm_min_vnd=5_000, bonus_max_ratio=0.2, cr_low_ratio=0.3, cr_high_ratio=0.7, topup_tolerance=0.01,
                      psi_t1=0.8, psi_t2=0.8, psi_t3=0.8, upper_band_t1=1.2, upper_band_t2=1.2, upper_band_t3=1.2,
                      min_share_t1=0.0, min_share_t2=0.0, min_share_t3=0.0,
                      d_min=500_000)


DEFAULT_DQ_RULES = dict(unmapped_max_share=0.02, reserve_max_ratio=0.10, fund_change_max_ratio=0.30,
                        pending_max_share=0.10)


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
        conn.execute("INSERT INTO dq_rule_set (version, unmapped_max_share, reserve_max_ratio, fund_change_max_ratio, "
                     "pending_max_share, created_by) VALUES (1, %(unmapped_max_share)s, %(reserve_max_ratio)s, "
                     "%(fund_change_max_ratio)s, %(pending_max_share)s, 'finance')", DEFAULT_DQ_RULES)


def create_policy(month_key: int, user_id: str = "analyst", **overrides) -> tuple[str, int]:
    values = DEFAULT_POLICY | overrides
    values["category_rules"] = Jsonb(values["category_rules"])
    policy_id = f"POL-{month_key}"
    with app_db() as conn:
        version = conn.execute("SELECT coalesce(max(version), 0) + 1 AS v FROM policy WHERE policy_id = %s",
                               (policy_id,)).fetchone()["v"]
        columns = ", ".join(values)
        conn.execute(f"INSERT INTO policy (policy_id, version, month_key, name, {columns}, created_by) "
                     f"VALUES (%s, %s, %s, %s, {', '.join(['%s'] * len(values))}, %s)",
                     (policy_id, version, month_key, f"Policy {month_key} v{version}", *values.values(), user_id))
    return policy_id, version


def approve_plan(month_key: int, policy: tuple[str, int]) -> dict:
    """An infeasible plan stays a draft and the month runs on organic traffic."""
    plan = create_plan(month_key, *policy, "analyst")
    if plan["solver_status"] != "OPTIMAL":
        return plan
    change_status("EXPOSURE_PLAN", plan["plan_id"], "submit", "analyst")
    change_status("EXPOSURE_PLAN", plan["plan_id"], "approve", "approver", "Replayed history")
    return plan


def simulate(month_key: int, user_id: str = "analyst") -> dict:
    summary = world.simulate_month(month_key, planned_impressions(month_key))
    with app_db() as conn:
        conn.execute("INSERT INTO month_simulation (month_key, summary, created_by) VALUES (%s, %s, %s)",
                     (month_key, Jsonb(summary), user_id))
    return summary


def pay_month(month_key: int, policy: tuple[str, int]) -> tuple[dict, list[str]]:
    etl.run(months.default_tau(month_key))
    snapshot = create_snapshot(month_key, "analyst")
    run_ids = create_runs(snapshot["snapshot_id"], *policy, "analyst")
    change_status("PAYOUT_RUN", run_ids[0], "submit", "analyst")
    change_status("PAYOUT_RUN", run_ids[0], "approve", "approver", "Replayed history")
    pay(run_ids[0], "finance")
    return snapshot, run_ids


def report(month_key: int, snapshot: dict, run_ids: list[str], simulated: dict, plan: dict | None) -> None:
    kpis = {(r["run_id"], r["kpi_name"]): r["value"] for r in run_query(warehouse(), "Q5", {"run_ids": run_ids, "prev_run_id": ""})[0]}
    impressions = simulated["impressions"]
    new_share = impressions["NEW"] / sum(impressions.values())
    line = [f"{month_key}: gate {'PASS' if snapshot['dq_passed'] else 'FAIL'}", f"NEW share {new_share:.1%}"]
    if plan:
        line.append(f"plan {plan['solver_status']} s_new {plan['s_new']:.1%} s_new_max {plan['s_new_max']:.1%}")
    for run_id, name in zip(run_ids, ("DSS", "B2", "B1")):
        line.append(f"{name} budget {kpis.get((run_id, 'budget_accuracy'), 0):.2%} "
                    f"below floor {kpis.get((run_id, 'floor_violations'), 0):.0f}")
    print(" | ".join(line), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--creators", type=int, default=2000)
    parser.add_argument("--start", default="2026-01", help="first month, YYYY-MM")
    parser.add_argument("--months", type=int, default=6)
    parser.add_argument("--history", type=int, default=5, help="months replayed, approved and paid; the rest stay open")
    args = parser.parse_args()
    start = date.fromisoformat(f"{args.start}-01")

    print("Resetting schemas and seeding the world", flush=True)
    reset_schemas()
    world.seed(args.creators, start, args.months)

    month_keys = []
    current = start
    for _ in range(args.months):
        month_keys.append(current.year * 100 + current.month)
        current = months.next_start(current)
    for k, month_key in enumerate(month_keys[:args.history]):
        policy = create_policy(month_key)
        plan = approve_plan(month_key, policy) if k else None
        simulated = simulate(month_key)
        snapshot, run_ids = pay_month(month_key, policy)
        report(month_key, snapshot, run_ids, simulated, plan)
    for month_key in month_keys[args.history:]:
        create_policy(month_key)
    if args.history and args.history < len(month_keys):
        open_month = month_keys[args.history]
        base = baseline_with_limit(open_month, f"POL-{open_month}", 1)
        last = {r["segment_code"]: float(r["last_impressions_m"]) for r in base}
        print(f"{open_month} baseline: NEW share {last['NEW'] / sum(last.values()):.1%}, "
              f"T {base[0]['total_impressions_m']:.1f}M, N_NEW {base[0]['new_creators']}, s_new {base[0]['s_new']:.1%}, "
              f"s_new_max {base[0]['s_new_max']:.1%}")
    print("Done. Open months:", month_keys[args.history:])


if __name__ == "__main__":
    main()
