# Creator Resource Allocation DSS

A decision support system (DSS) for a short-video platform, built for the course CO4031 Data Warehouse and Decision Support Systems (HCMUT). Every month the system helps decide **how much traffic** each creator segment receives (the Plan) and **how much money** each creator is paid from a fixed fund (the Pay), on top of a data warehouse that integrates six heterogeneous source databases.

## Business problem

The platform pays its creators every month from a fixed fund of 5 bn VND; 4% is held back for late fraud findings and 4.8 bn VND is distributed. Creators earn per 1,000 qualified views (views of at least 5 seconds) at a rate (RPM) set per content category, and protected Tier 1 creators are promised at least 90% of last month's pay. Two linked decisions recur every month:

- **Plan, before the month:** the number of feed impressions for each segment (NEW, Tier 1, Tier 2, Tier 3).
- **Pay, after the month:** the RPM of each of five categories and a top-up for protected creators.

Traffic decides views and views decide pay, and the decisions face three conflicts (slide 5): spending exactly the budget against keeping the floors (a Tết surge makes last month's rates overspend, a uniform cut breaks the floors); maximizing watch time against giving new creators a fair start; paying on time against paying only views whose fraud audit is complete. The DSS writes the goals as two linear programs, compares them with two simple baselines, and supports the people who set the policy, approve one result per month and pay creators.

## Architecture

![Architecture: six sources, three subsystems, the decision makers](docs/diagrams/architecture.png)

*Figure 1. Six source databases feed the data management subsystem; the model management subsystem reads its marts; the user interface serves the three decision makers.*

The DSS has the three classic subsystems and the decision maker (slide 13):

- **Data management.** A ClickHouse warehouse loaded by an ETL written in SQL: `raw` copies of the sources, `stg` views that clean and standardize them (bad rows are set aside with a reason and retried), a star schema with a Type 2 creator dimension, monthly marts frozen per snapshot, and a six-check quality gate.
- **Model management.** The Pay LP (two stages: minimize top-up, then keep rates close to last month), the Plan LP (maximize watch time under total traffic, a minimum NEW share, a band around last month and the budget), baselines B1 (keep rates) and B2 (same cut for all), versioned policies, a run registry, what-if sweeps, goal-seeking and exact reruns.
- **User interface.** A React application with one page per step of the monthly cycle (Plan, Recommender, Pay, Review) and a Models page; it compares runs side by side, explains any payout and enforces one approval per month.
- **Decision makers.** Lan (Analyst) prepares plans and payouts, Minh (Approver) approves them, Hoa (Finance) pays creators from the approved file.

**Two stores.** ClickHouse holds the warehouse (dimensions, facts, marts, per-creator results, settlement ledger, KPIs): the workload is monthly scans over event-scale data with append-only loads, which suits a column store with monthly partitions and sort keys on creator and date. PostgreSQL holds the application records (users, snapshots, policies, runs, plans, decision log): few rows whose status changes, which need transactions and constraints such as "one approved payout run per month", enforced by a partial unique index even when two people approve at the same instant. The six simulated sources run on PostgreSQL (three databases) and MySQL (three databases) to reproduce the heterogeneity of real sources.

Details: [docs/architecture.md](docs/architecture.md).

## Repository layout

| Path | Content |
| --- | --- |
| `Creator Resource Allocation Decision Support System.pdf` | The slide deck (29 slides) |
| `docs/` | Detailed documentation (see the list at the end of this page); `docs/diagrams/` holds the figures |
| `dw-schema.md` | Warehouse and application schema 1.3, with the queries Q1 to Q15 and X1 to X6 |
| `creator-resource-allocation-dss-spec-v2.md` | Specification: the problem, both models, KPIs, queries, data requirements |
| `dw-schema-ddl.sql` | Warehouse DDL: 43 tables and 18 views (raw, stg, core, mart, results) |
| `dss-app-schema.sql` | Application database DDL: 6 tables |
| `sources/` | DDL of the six source databases, one file per database |
| `be/app/world.py` | World simulator: writes each month into the six sources |
| `be/app/sources.py`, `be/app/etl.py`, `be/app/etl_sql/` | Source attachment and the ETL (extract, reference, creator history, videos, facts, month swaps, rejects, counts) |
| `be/app/sql/` | Q1 to Q15 and X1 to X6 as `Q01-payout-input-by-category.sql` ... `X06-data-freshness.sql`, generated from `dw-schema.md` §5 by `python3 be/scripts/extract_queries.py` |
| `be/app/app_sql/` | SQL owned by the application: settlement ledger, creator inputs, protected creators for the plan, run creators |
| `be/app/solver.py`, `be/app/modeling.py` | Pay LP, Plan LP, largest-remainder rounding; what-if sweep and goal-seeking |
| `be/app/snapshot.py`, `payout.py`, `exposure.py`, `workflow.py` | Snapshot and gate, payout runs (rerun, Finance pay), plans, approvals |
| `be/app/bootstrap.py`, `be/app/main.py` | History replay; HTTP API |
| `be/tests/` | Unit and integration tests, with hand-checked fixtures in `fixtures/` |
| `fe/src/` | User interface (React 19, Vite, Ant Design, Recharts) |
| `docker-compose.yml` | ClickHouse, PostgreSQL, MySQL, backend and front end |

## How to run

Requirements: Docker with the Compose plugin.

```bash
docker compose up -d --build --wait
docker compose exec be python -m app.bootstrap        # about 75 seconds
```

Open the user interface at http://localhost:18080. The API documentation is at http://localhost:18000/docs.

The bootstrap:

1. resets the warehouse, the application database and the six source databases;
2. seeds the simulated world: 2,000 creators joined since June 2024, reference data with dirty values, fund budgets, the first capacity forecast;
3. replays January to May 2026 through the real workflow: policy, plan (from February) submitted and approved, the month simulated with the plan, ETL, snapshot and gate, three payout runs, the DSS run submitted and approved, Finance pays; a month whose plan is infeasible runs on organic traffic;
4. leaves June 2026 open with a policy only.

Options: `--creators`, `--start` (first month, `YYYY-MM`), `--months`, `--history` (months replayed).

The compose file is for local demonstration only: the databases use trust authentication or an empty password, and the demo users have no passwords.

## Demonstration: the June cycle

Select the user in the top right corner ("Signed in as"); the workflow checks the roles. Each page has its own address: `#plan`, `#recommender`, `#pay-data`, `#pay-payouts`, `#review`, `#models`.

| # | User | Page | Action | What it shows |
| --- | --- | --- | --- | --- |
| 1 | Lan (Analyst) | 01 Plan | Adjust the tier floors or d_min (impressions per new creator) and **Save as new version** (optional); **Calculate plan** | Traffic this month (T about 1,664 M impressions), the minimum share for new creators (10.2%) and its limit (31.4%), the plan per creator group, the watch-time curves, the two goal-seeking questions |
| 2 | Lan | 01 Plan | **Submit for approval** | |
| 3 | Minh (Approver) | 01 Plan | **Approve** | Chip *Plan approved* |
| 4 | Lan | 02 Recommender | **Run the month** | Impressions served against organic traffic per group; views respond less than proportionally |
| 5 | Lan | 03 Pay, Month data | **Load from sources**, then **Freeze month and run checks** | Rows received, set aside and accepted per source; the six checks of the quality gate |
| 6 | Lan | 03 Pay, Payouts | **Calculate payouts** | The three approaches (Recommended, Same cut for all, Keep last month's rates); comparison; rates per category; income change by tier; click a creator for the explanation of the payout |
| 7 | Lan | 03 Pay, Payouts | **Submit for approval** on *Recommended* | |
| 8 | Hoa (Finance) | 03 Pay, Payouts | (no approval button) | Finance cannot approve |
| 9 | Minh | 03 Pay, Payouts | **Approve** | A second approval in the same month is refused |
| 10 | Hoa | 03 Pay, Payouts | **Pay creators**, **Download payout file** | Status *Paid*; the payslips are written to the Finance source |
| 11 | anyone | 03 Pay, Payouts or Models | **Reproduce this run** | "Reproduced exactly" |
| 12 | anyone | 04 Review | | Plan against actual per group; insights (retention, new creators, recommendation tests, traffic concentration, viewing quality, payout by province, data freshness) |

A page-by-page description of every figure is in [docs/user-guide.md](docs/user-guide.md).

## Results of the replayed history

Bootstrap output with 2,000 creators and the default policy (fund 5 bn VND, reserve 4% carried into the next month, floor 90% of the mean pay of the last three months, ψ = 0.8 and upper band 1.2 for every tier, d_min = 500,000 impressions per new creator):

| Month | Gate | NEW share of impressions | Plan | Recommended (DSS): budget used / below floor | Same cut for all (B2) | Keep last month's rates (B1) |
| --- | --- | ---: | --- | --- | --- | --- |
| January 2026 | PASS | 10.2% | none (first month) | 100.00% / 0 | 100.00% / 0 | 98.03% / 0 |
| February 2026 (Tết) | PASS | 8.6% | infeasible (s_new 8.7%, s_new_max 44.8%) | 100.00% / 0 | 100.00% / 42 | 126.58% / 10 |
| March 2026 | PASS | 9.4% | optimal (s_new 9.4%, s_new_max 19.1%) | 100.00% / 0 | 100.00% / 48 | 91.86% / 62 |
| April 2026 | PASS | 12.3% | optimal (s_new 9.3%, s_new_max 31.8%) | 100.00% / 0 | 100.00% / 79 | 98.11% / 82 |
| May 2026 | PASS | 10.3% | optimal (s_new 10.3%, s_new_max 31.7%) | 100.00% / 0 | 100.00% / 53 | 99.56% / 54 |
| June 2026 | open | 10.3% (baseline) | T 1,664.3 M impressions, 341 new creators, s_new 10.2%, s_new_max 31.4% | | | |

**February (Tết).** Entertainment views surge between 10 and 25 February. The budget is 5.0 bn VND (4.8 bn plus January's reserve of 200 million). Keeping January's rates would cost 126.58% of the budget; cutting every rate by the same factor leaves 42 protected creators below their floor. The recommended split spends exactly the budget with no creator below the floor: it cuts Entertainment and General most (Entertainment from 9,588 to 6,883 VND, −28.2%), keeps Education close to January (−8.6%), and pays about 141 million VND of top-up. The February **plan** is infeasible under the slide model: the capacity forecast is about 30% above January's traffic while the budget constraint prices impressions at January's pay per impression, so a plan exists only for a ψ well below the default; February therefore runs on organic traffic. This is intended behaviour and a discussion point ([docs/model-management.md](docs/model-management.md) §7.4).

**Reproducibility.** Rerunning the May DSS run from its snapshot and policy reproduces all 2,530 creators with a difference of 0 VND.

## Tests

**Unit tests** (solvers on the hand-solved examples of slides 8, 10, 11 and 27; the SQL of `be/app/sql/` in sync with `dw-schema.md`) run on the host:

```bash
cd be && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q tests
```

The integration tests are skipped unless `DSS_INTEGRATION=1`.

**Integration tests** (sources, ETL, warehouse queries, simulator, API flow) need the running compose stack. They are run in a container of the backend image on the compose network, with the current code mounted, **one file at a time**, because the test files share the ClickHouse source databases `src_*`:

```bash
docker compose build be -q
docker run --rm --network creator-dss_default \
  -e DSS_INTEGRATION=1 -e CH_HOST=clickhouse -e PG_HOST=postgres -e PG_USER=dss -e PG_DATABASE=dss \
  -e MYSQL_HOST=mysql -e MYSQL_USER=root -e SCHEMA_DIR=/srv/schema \
  -v "$PWD/be/app:/srv/app" -v "$PWD/be/tests:/srv/tests" -v "$PWD:/srv/schema" -w /srv \
  creator-dss-be python -m pytest -q tests/test_etl.py
```

Repeat with `tests/test_sources.py`, `tests/test_warehouse_checks.py`, `tests/test_world.py` and `tests/test_api_flow.py`. The ETL, warehouse, source and simulator tests use their own databases (`dw_etl_check`, `dw_check`, `dw_world_check` and prefixed copies of the sources); **`test_api_flow.py` resets the demonstration databases** (it runs a small bootstrap), so run the bootstrap again afterwards.

## Known limitations

The main limitations are: the Plan assumes that views scale proportionally with traffic while the simulated audience saturates (Gap 1 of slide 28); a floor at 90% of a surge month requires large top-ups (Gap 2); no scale test at 10 times the data; a few ETL edge cases (late CRM changes do not re-key loaded facts, a month deleted entirely by Finance keeps its rows, category mapping validity dates are ignored); simulator tier drift; plans that swing to band edges; goal-seeking with a zero top-up target is often unreachable on real data; reruns read the previous month's approved rates as they are now; integration tests must run one at a time; demo security only. Each is described with its impact and a suggested remedy in [docs/limitations.md](docs/limitations.md).

## Documents

| Document | Content |
| --- | --- |
| [docs/architecture.md](docs/architecture.md) | Components, containers, end-to-end data flow, the two stores, the monthly cycle, roles and permissions, deployment |
| [docs/data-management.md](docs/data-management.md) | The seven data-management ideas of slide 16 with worked examples (key section of the course) |
| [docs/model-management.md](docs/model-management.md) | Model base, directory and execution; policies; run life cycle; what-if, goal-seeking, baselines, rerun |
| [docs/simulation.md](docs/simulation.md) | The world simulator: sources written, dirty data, Tết, fraud and audits, plan response, calibration |
| [docs/api.md](docs/api.md) | Every HTTP endpoint with role, request and response |
| [docs/user-guide.md](docs/user-guide.md) | Page-by-page guide for each role and the meaning of every figure |
| [docs/limitations.md](docs/limitations.md) | Known limitations, impact and remedies |
| [docs/related-work.md](docs/related-work.md) | Payout programs of existing platforms and research on fair exposure, compared with the two models |
| [dw-schema.md](dw-schema.md) | Warehouse and application schema 1.3 and the SQL of every query |
| [creator-resource-allocation-dss-spec-v2.md](creator-resource-allocation-dss-spec-v2.md) | Specification v2 |
