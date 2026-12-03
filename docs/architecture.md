# Architecture

This document describes the architecture of the Creator Resource Allocation Decision Support System: its components and the containers that run them, the end-to-end data flow, the choice of the two data stores, the monthly decision cycle, the roles and their permissions, and the deployment. Slides 12 to 15 of the presentation summarize the same material.

## 1. Purpose and type of system

A short-video platform pays its creators every month from a fixed fund (5 bn VND, of which 4% is held back for late fraud findings and 4.8 bn VND is distributed). Two linked decisions recur every month: before the month, how many feed impressions each creator segment receives (the **Plan**); after the month, the rate per 1,000 qualified views of each content category and the top-ups for protected Tier 1 creators (the **Pay**). The decisions conflict in three ways (slide 5): spending exactly the budget against keeping the promise to top creators, maximizing watch time against giving new creators a fair start, and paying on time against paying only checked views.

The system is a **compound DSS** (data-driven and model-driven) for a recurring, semi-structured, tactical decision (slide 15):

- the linear programs solve the structured part; people set the budget and the policy knobs, judge the results and approve;
- the decisions are sequential (Plan feeds Pay every month) and the cycle covers all phases of a decision (intelligence, design, choice, implementation);
- the analytics cover four levels: descriptive (comparison of runs), diagnostic (explanation of one payout), predictive (forecast pay and top-up of a plan) and prescriptive (the Plan and Pay LPs).

A spreadsheet cannot hold the event volume, keep row-level history or run the LPs at this size, and a dashboard tool has no built-in optimization or approval workflow (slide 12); the DSS provides data, optimization, history and approval together.

## 2. Components

![Architecture: six sources, three subsystems, the decision makers](diagrams/architecture.png)

*Figure 1. The six source databases feed the data management subsystem; the model management subsystem reads the marts; the user interface serves the three users.*

| Component | Responsibility | Implementation |
| --- | --- | --- |
| **Sources** (6 databases, 6 teams) | Operational data: videos, plays, daily statistics, impressions, capacity forecasts, fraud audits, creators and contracts, payouts and budgets, reference lists | Three PostgreSQL databases (`video_analytics`, `trust_safety`, `reference`) and three MySQL databases (`content_distribution`, `creator_crm`, `finance`), DDL in `sources/`, filled by the world simulator `be/app/world.py` |
| **Data management** | Acquire the sources as of a cut-off, clean and standardize them, keep history, build the star schema, freeze the monthly inputs, run the quality gate | ClickHouse warehouse (`dw-schema-ddl.sql`); ETL in `be/app/etl.py` and `be/app/etl_sql/`; marts and gate in `be/app/sql/` (Q1, Q2, Q9, Q12); snapshot in `be/app/snapshot.py`. See [data-management.md](data-management.md). |
| **Model management** | Model base (Pay LP, Plan LP, baselines B1 and B2), model directory, execution on a frozen snapshot, versioned policies, run registry, what-if, goal-seeking, rerun | `be/app/solver.py`, `be/app/modeling.py`, `be/app/payout.py`, `be/app/exposure.py`, `be/app/workflow.py`; records in PostgreSQL (`dss-app-schema.sql`). See [model-management.md](model-management.md). |
| **User interface** | One page per step of the monthly cycle and a Models page: compare runs side by side, explain each payout, approve one run, pay | React 19, Vite, Ant Design and Recharts in `fe/src/`, served by nginx. See [user-guide.md](user-guide.md). |
| **Decision makers** | Analyst (Lan), Approver (Minh), Finance (Hoa) | Demo users in `app_user`, selected in the user interface |

The HTTP API (FastAPI, `be/app/main.py`) connects the user interface to the two subsystems; its endpoints are listed in [api.md](api.md).

## 3. Containers

`docker-compose.yml` defines five services (project name `creator-dss`):

| Service | Image | Host port | Role |
| --- | --- | --- | --- |
| `clickhouse` | `clickhouse/clickhouse-server:24.8` | 18123 (HTTP 8123) | Warehouse database `dw`; reads the six sources through its PostgreSQL and MySQL database engines |
| `postgres` | `postgres:16-alpine` | 15432 | Application database `dss`, and the source databases `video_analytics`, `trust_safety` and `reference` |
| `mysql` | `mysql:8.0` (native password plugin, `utf8mb4`) | 13306 | Source databases `content_distribution`, `creator_crm` and `finance` |
| `be` | Built from `be/Dockerfile` (Python 3.12, FastAPI, Uvicorn, SciPy with HiGHS, NumPy, clickhouse-connect, psycopg, PyMySQL) | 18000 | HTTP API, ETL, solvers, simulator and bootstrap; the image contains the DDL files and the sources' DDL under `/srv/schema` |
| `fe` | Built from `fe/Dockerfile` (Node 20 build, nginx 1.27) | 18080 | Static user interface; nginx forwards `/api/` to `be:8000` with a 300-second read timeout |

The three database services have health checks; `be` starts only when all three are healthy. Data is kept in three named volumes (`clickhouse-data`, `postgres-data`, `mysql-data`).

## 4. End-to-end data flow

The flow below follows one month `m` from the world to the user interface.

1. **World → sources.** When the Analyst runs the month (Recommender page), `world.simulate_month(m, plan)` writes the month's operational data into the six source databases: new creators and CRM promotions, video uploads, daily statistics, daily impressions, audits (some dated after the month), event samples, and the capacity forecast for month `m + 1`. If a plan was approved for `m`, each segment's impressions follow it and views respond with a saturating curve. Details: [simulation.md](simulation.md).
2. **Sources → raw.** After month close, the Analyst loads the month (Month data page). `etl.run(as_of)` attaches the sources to ClickHouse and copies the rows stamped at or before the cut-off `as_of` (noon UTC three days after month end) into the 15 `raw_*` tables.
3. **raw → stg → core.** The `stg_*` views standardize the rows; rows that cannot load go to `stg_rejected` and are retried by later batches. The core star schema is loaded in dependency order: calendar and category mapping, creator versions (SCD Type 2), videos, facts; touched months are rebuilt and swapped in as whole partitions.
4. **core → mart (snapshot).** The Analyst freezes the month: `snapshot.create_snapshot(m)` runs Q1 and Q2 (payout inputs per creator and category, and per creator, with audits as known at τ and the frozen audit adjustments) and Q9 (the six-check quality gate), and records the snapshot in PostgreSQL.
5. **mart → models.** The Analyst calculates payouts: `payout.create_runs` reads the snapshot's marts (Q3) and one policy version, and runs the Pay LP and the two baselines. For the next month, `exposure.create_plan` builds the segment baseline (Q12, Q13) from this month's approved run and the next month's capacity forecast, and runs the Plan LP.
6. **models → stores.** Per-creator results, rates, KPIs and plan segments go to the warehouse (`dss_*` tables); the run and plan records, their statuses and the decision log go to PostgreSQL, as does the summary of each simulated month (`month_simulation`).
7. **stores → user interface.** The API serves comparisons (Q5, Q6), explanations (Q7), the plan baseline and plans (Q13), plan against actual (Q14), insights (Q10, Q15, X1 to X6), run registries and the decision log.
8. **Approval and payment back to the sources.** When the Approver approves a run, the settlement ledger is written in the warehouse. When Finance pays it, the payslips are written into the Finance source database (`finance.creator_payout`); the next ETL batch brings them back as `fact_finance_payout_month`, which provides next month's "last month's pay" and floors.

## 5. Why two stores

| | ClickHouse (warehouse) | PostgreSQL (application records) |
| --- | --- | --- |
| Workload | Monthly scans and aggregations over event-scale data (at full scale about 600 M plays and 1.5 B impressions per month); append-only loads; corrections as new row versions | Few rows (users, snapshots, policies, runs, plans, log) whose status changes; concurrent approvals |
| Strengths used | Column storage and compression, monthly partitions, sort keys on creator and date, partition replacement for atomic month rebuilds, database engines that read PostgreSQL and MySQL directly, `ASOF` joins for version resolution | Transactions, row locks (`SELECT ... FOR UPDATE`), foreign keys, check constraints, partial unique indexes ("one approved payout run per month", enforced even when two people approve at the same instant) |
| Limits accepted | No efficient in-place update and no multi-row transactions: changed rows are inserted with a higher `_version` and read with `FINAL` or `argMax` | Unsuited to scanning hundreds of millions of rows |

The two stores share identifiers only. Results with one row per creator stay in ClickHouse, where queries join them with the facts; the API passes the identifiers of approved runs and plans, and the policy values, to those queries as parameters.

The sources use both PostgreSQL and MySQL on purpose: the heterogeneity of the sources (different engines, naming conventions, types and time zones) is part of the data management problem the system demonstrates.

## 6. The monthly cycle

![The monthly cycle as a swimlane of the three users](diagrams/monthly-cycle.png)

*Figure 2. One month: Plan before the month, the Recommender during it, Pay after month close, Review against the plan; who acts at each step.*

| Step | When | Who | What happens | Pages |
| --- | --- | --- | --- | --- |
| 1. Plan | Before the month | Analyst prepares; Approver approves | Adjust the Plan settings of the policy (ψ, bands, d_min, fund, floor), try them and save them as a new version; calculate the plan; study the trade-off curves; submit the plan; the Approver approves one plan for the month | Plan |
| 2. Recommender | During the month | Analyst (demonstration) | The recommender serves each segment the approved impressions; in the demonstration, "Run the month" simulates the month, writes it to the sources and stores its summary. Without an approved plan the month runs on organic traffic. | Recommender |
| 3. Pay | After month close | Analyst prepares; Approver approves; Finance pays | Load the month from the sources; freeze it and run the quality gate; calculate the three payout scenarios; compare them and explain individual payouts; ask the goal-seeking questions and try Pay settings (payout rules, category priorities, fund, floor) before saving them as a new policy version; submit the recommended run; the Approver approves it; Finance pays from the approved file | Pay: Month data, Payouts |
| 4. Review | After payment | Everyone | Compare planned with delivered impressions and forecast with actual pay per segment; read the insights; recalibrate the next plan | Review |

The **Models** page is available at any time: the model base and directory, the policy versions of the month, the run registry with reproduction, and the decision log.

The bootstrap (`python -m app.bootstrap`) replays this cycle automatically for January to May 2026 and leaves June open, so that the demonstration can walk through one complete month by hand.

## 7. Roles and permissions

The three users of slide 14 are demo users without passwords; the user interface sends the selected user in the `X-User` header, and the API checks the user's role.

| Action | Analyst (Lan) | Approver (Minh) | Finance (Hoa) |
| --- | :---: | :---: | :---: |
| Read every page, run what-if and goal-seek, rerun a run, export an approved run | Yes | Yes | Yes |
| Save a policy version | Yes | No | No |
| Calculate a plan | Yes | No | No |
| Run the month (simulate) | Yes | No | No |
| Try Pay or Plan settings without storing them (trial) | Yes | No | No |
| Load a month (ETL), freeze a month (snapshot) | Yes | No | No |
| Calculate payouts | Yes | No | No |
| Submit a plan or a run | Only the user who created it | | |
| Approve or reject (with a reason) a plan or a run | No | Yes, if not its creator | No |
| Save a new version of the business limits of the quality gate | No | Yes | Yes |
| Pay an approved run | No | No | Yes |

Additional rules: an infeasible plan or run cannot be approved; a payout run can be approved only when its snapshot passed the quality gate; at most one plan and one payout run per month can be approved (database constraint); only an approved run can be paid or exported. A paid month is closed: the API refuses with 409 to simulate, load, freeze, save a policy version, calculate runs or plans, or run trials for it. Every status change is recorded in the decision log, with the reason of a rejection.

## 8. Deployment

Requirements: Docker with the Compose plugin.

```bash
docker compose up -d --build --wait
docker compose exec be python -m app.bootstrap        # about 75 seconds for 2,000 creators
```

The user interface is then available at `http://localhost:18080` and the interactive API documentation at `http://localhost:18000/docs`.

The bootstrap resets the warehouse, the application database and the six source databases, seeds the simulated world (2,000 creators by default, joined from June 2024), and replays January to May 2026 through the full cycle; June receives a policy only. Options: `--creators`, `--start` (first month, `YYYY-MM`), `--months` (horizon), `--history` (months replayed, approved and paid).

**Configuration.** The backend reads its connections from environment variables: `CH_HOST`, `CH_PORT`, `CH_USER`, `CH_PASSWORD`, `CH_DATABASE` (default `dw`) for ClickHouse; `PG_HOST`, `PG_PORT`, `PG_USER`, `PG_PASSWORD`, `PG_DATABASE` (default `dss`) for PostgreSQL; `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD` for MySQL; `SCHEMA_DIR` for the location of the DDL files. In the provided compose file the passwords are not set.

**Security of the demonstration.** The compose file is for local demonstration only: PostgreSQL uses trust authentication, MySQL allows an empty root password, and the demo users have no passwords. Any shared environment must set database passwords through the environment variables above and add real authentication in front of the API.

**Development without containers for the front end.** `npm run dev` in `fe/` starts Vite, which forwards `/api` to `http://localhost:18000`.

**Tests.** Unit tests run on the host; integration tests run in a container on the compose network, one file at a time. The commands are in the [README](../README.md#tests).
