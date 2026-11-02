# Creator Resource Allocation DSS

Decision support system for a short-video platform: every month it decides **how much traffic** each creator segment gets (exposure plan) and **how much money** each creator is paid (RPM per category plus top-ups), on top of a data warehouse.

Design documents:

- [creator-resource-allocation-dss-spec-v2.md](creator-resource-allocation-dss-spec-v2.md): the problem, both models, KPIs, queries.
- [dw-schema.md](dw-schema.md): warehouse and application schema (v1.2), with the queries Q1 to Q15 and X1 to X6.

## Architecture

```
 fe (React + Vite + Ant Design, nginx)  ──/api──►  be (FastAPI, SciPy/HiGHS)
                                                    │                │
                                         warehouse  ▼                ▼  application records
                                          ClickHouse                 PostgreSQL
                     dimensions, facts, marts, run results       policies, snapshots, runs, plans,
                     per creator, settlement ledger, KPIs        approval status, decision log
```

**Why two databases.**

- **ClickHouse for the warehouse.**
  - Workload: monthly scans and aggregations over event-scale data (about 600 M plays and 1.5 B impressions per month at full scale), append-only loads, and corrections handled as new row versions.
  - Why it fits: column storage with monthly partitions and sort keys on `creator_id` and date keeps these scans fast and compact.
- **PostgreSQL for the application.**
  - Workload: few rows whose status changes, and that need transactions and real constraints. Example: "one approved payout run per month" is a partial unique index, enforced even when two people approve at the same time. A column store cannot enforce this.
  - Results with one row per creator stay in ClickHouse, where the queries join them with the facts. The API passes the ids of approved runs and plans to those queries.

## Run it

Requirements: Docker with Compose.

```bash
docker compose up -d --build --wait
docker compose exec be python -m app.bootstrap      # about 10 s
```

Open http://localhost:18080. The API is at http://localhost:18000/docs.

The bootstrap does the following:

1. Resets both databases.
2. Generates mock data: 2,000 creators, January to June 2026, a Tết surge in February, fraud, late audits, new creators (who need more impressions per view), mid-period promotions.
3. Replays January to May through the real workflow: snapshot, three runs (DSS, B2, B1), submit, approve, then a stand-in Finance payment.

June is left open for you. Options: `--creators`, `--start`, `--months`, `--history`.

## Demo walk-through (June)

Switch the user in the top right; the workflow checks roles. Each step has its own link (`#data`, `#payout`, `#exposure`, `#analytics`).

| Step | User | Page | What happens |
| --- | --- | --- | --- |
| 1 | Lan (analyst) | Month data | **Prepare month data**: freezes the month and runs the data checks |
| 2 | Lan | Creator payouts | Adjust the policy if you like (**Save as new version**), then **Calculate payouts** |
| 3 | Lan | Creator payouts | Compare the three approaches (budget used, protected creators below their floor, share paid on views), rates per category, income change by tier, and any creator's detail. **Send for approval** the recommended one |
| 4 | Hoa (finance) | Creator payouts | May **Reject**; cannot approve |
| 5 | Minh (head) | Creator payouts | **Approve**. A second approval in the same month is refused. **Download payout file** |
| 6 | Lan | Traffic plan | Set the minimum share for new creators and the band for established creators, then **Calculate plan**. Repeat with several shares to draw the watch-time curve; above the maximum shown, the result is "Not possible" |
| 7 | Minh | Traffic plan | Approve a plan. The last table compares it with the month's traffic and payout |
| 8 | anyone | Insights | Tier 1 retention, new creators, recommendation tests, traffic concentration, viewing quality, payout by province, data freshness |

To compare with the proposal, look at February 2026 (Tết):

| Approach | Budget used | Protected creators below their floor |
| --- | ---: | ---: |
| Keep last month's rates | 137% (overspend) | 4 |
| Same cut for all | 100% | 33 |
| Recommended | 100% | 0 |

The recommended split cuts the Entertainment rate, where Tết inflated views, and keeps Education close to last month.

## Tests

```bash
cd be && python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q tests            # solvers (hand-solved examples) + SQL in sync with dw-schema.md
docker compose exec -e DSS_INTEGRATION=1 be python -m pytest -q tests   # + warehouse checks and full API flow
```

The warehouse checks use their own database (`dw_check`); the API flow approves June, so run the bootstrap again afterwards.

## Layout

| Path | Content |
| --- | --- |
| `dw-schema-ddl.sql`, `dss-app-schema.sql` | DDL of the warehouse (36 tables) and of the application database (6 tables) |
| `be/app/sql/` | Q1 to Q15, X1 to X6, generated from `dw-schema.md`: `python3 be/scripts/extract_queries.py` |
| `be/app/app_sql/` | SQL owned by the application: mock data generator, settlement ledger, Finance stand-in, helpers |
| `be/app/solver.py` | Payout LP (two stages) and exposure LP (four variables) |
| `be/app/{snapshot,payout,exposure,workflow}.py` | Monthly snapshot, payout runs, exposure plans, approvals |
| `fe/src/` | Dashboard: one tab per step of the monthly cycle |
| `be/tests/` | Solver tests, SQL sync test, warehouse checks on a small hand-checked dataset (`fixtures/`, own database `dw_check`), API flow |

## Limits of the MVP

- **No pipelines from the six source databases.** Mock data is generated directly into the core tables. The raw and staging layers exist only as DDL examples.
- **Demo users without passwords.** PostgreSQL runs with trust authentication for local use only.
- **Stand-in Finance.** Finance payments are simulated after approval.
- **Fixed defaults.** The first month uses a default last-month RPM of 10,000 VND, and the exposure top-up forecast uses a fixed 90% floor (both marked `shortcut:` in the code).
