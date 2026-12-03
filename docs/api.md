# HTTP API

The backend exposes a JSON API over HTTP, implemented with FastAPI in [be/app/main.py](../be/app/main.py). With the compose stack running, it is reachable at `http://localhost:18000` (directly) and at `http://localhost:18080/api/...` (through the nginx server of the user interface). The interactive OpenAPI documentation is at `http://localhost:18000/docs`.

## 1. Conventions

**Users and roles.** The demonstration has three users without passwords: `analyst` (Lan, role `ANALYST`), `approver` (Minh, role `APPROVER`) and `finance` (Hoa, role `FINANCE`). An endpoint that changes data identifies the user through the request header `X-User: <user_id>`. For these endpoints:

| Situation | Response |
| --- | --- |
| Header missing | 422 (request validation error) |
| Unknown user | 401 `Unknown user` |
| Endpoint restricted to a role and the user has another role | 403 `Only the analyst can do this` (or `finance`) |

Read-only endpoints and the model-management calculations (what-if, goal-seek, rerun, export) do not require the header.

**Errors.** Errors are returned as `{"detail": "<message>"}` with the status codes 400, 401, 403, 404, 409 or 422. The most frequent business errors are 409 (a rule of the workflow or of the data prevents the action) and 404 (unknown identifier).

**Closed months.** A month whose approved payout run is paid is closed. Every endpoint that would add data or results to such a month returns 409 `This month is paid and closed: nothing can be loaded, frozen or calculated for it`: simulate, ETL, snapshots, policies, payout runs, pay trials, plans and plan trials. The month is identified by `month_key` or, for payout runs and pay trials, by the month of the snapshot. Read-only endpoints, goal seeking, rerun and export remain available, so a paid month can still be explained and reproduced.

**Identifiers and units.** Months are integers `yyyymm` (`202606`). Snapshots are `SNAP-yyyymm-nn`, payout runs `RUN-yyyymm-nnn`, plans `EXP-yyyymm-nn`, policies `POL-yyyymm` with an integer version. Amounts are in VND unless stated otherwise. In plan inputs and results, impressions are in millions, watch time per impression in seconds and pay per impression in VND (slide units); a plan's `watch_time` from the what-if and goal-seek endpoints is in million seconds. Ratios (shares, changes, ψ) are fractions, not percentages. Date-times are ISO 8601.

## 2. Endpoint summary

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| GET | `/api/users` | any | List the demo users |
| GET | `/api/months` | any | Months of the horizon with their progress flags |
| GET | `/api/months/{month_key}/overview` | any | Snapshots, policies, runs, plans and decision log of a month |
| POST | `/api/world/{month_key}/simulate` | Analyst | Run the month in the simulated world (Recommender step) |
| GET | `/api/world/{month_key}/summary` | any | Stored summary of a month that has run |
| POST | `/api/etl/{month_key}` | Analyst | Load the sources as of the month's cut-off |
| GET | `/api/etl/{month_key}/layers` | any | Row counts per layer and source, and unresolved rejects |
| POST | `/api/snapshots` | Analyst | Freeze a month and run the quality gate |
| GET | `/api/dq-rules` | any | Versions of the business limits of the quality gate, newest first |
| POST | `/api/dq-rules` | Approver, Finance | Save a new version of the business limits |
| GET | `/api/policies` | any | Policy versions, optionally of one month |
| POST | `/api/policies` | Analyst | Save a new policy version |
| POST | `/api/runs` | Analyst | Calculate the three payout scenarios |
| GET | `/api/runs` | any | Run registry, optionally of one month |
| GET | `/api/months/{month_key}/compare` | any | KPIs, rates and income change of the month's runs |
| GET | `/api/runs/{run_id}/creators` | any | Creators of a run, largest payout first |
| GET | `/api/runs/{run_id}/creators/{creator_id}` | any | Explanation of one creator's payout |
| POST | `/api/runs/{run_id}/rerun` | any | Recompute a run and compare with the stored result |
| POST | `/api/runs/{run_id}/seek-floor` | any | Goal-seek the highest floor ratio within a top-up limit |
| POST | `/api/runs/{run_id}/seek-fund` | any | Goal-seek the smallest budget that limits the largest rate cut |
| POST | `/api/runs/{run_id}/pay` | Finance | Pay an approved run |
| POST | `/api/trials/pay` | Analyst | Try Pay settings on a snapshot without storing anything |
| POST | `/api/trials/plan` | Analyst | Try Plan settings on a month without storing anything |
| GET | `/api/runs/{run_id}/export` | any | Payout file (CSV) of an approved or paid run |
| POST | `/api/decisions/{object_type}/{object_id}/{action}` | per action | Submit, approve or reject a run or a plan |
| GET | `/api/models` | any | Model base and directory |
| GET | `/api/exposure/{month_key}/baseline` | any | Plan inputs per segment |
| POST | `/api/exposure/plans` | Analyst | Calculate a plan from a policy version |
| GET | `/api/exposure/{month_key}/plans` | any | Plans of a month with their segment rows |
| GET | `/api/exposure/{month_key}/review` | any | Plan against actual |
| POST | `/api/exposure/sweep` | any | What-if sweep over s_new and ψ |
| POST | `/api/exposure/budget-sweep` | any | Optimal watch time for a range of budgets |
| GET | `/api/analytics` | any | List of the additional analyses |
| GET | `/api/analytics/{name}` | any | Result of one analysis for a month |

## 3. Months and users

### GET /api/users

Response: a list of `{"user_id", "display_name", "role"}`.

### GET /api/months

Lists the months that have a Finance fund budget (the simulated horizon), each with progress flags:

```json
[{"month_key": 202606, "plan_approved": false, "simulated": false, "loaded": false,
  "snapshot": false, "payout_approved": false, "paid": false}]
```

| Flag | True when |
| --- | --- |
| `plan_approved` | The month has an approved exposure plan |
| `simulated` | The Content Distribution source has daily impressions in the month |
| `loaded` | An ETL batch with the month's cut-off has run |
| `snapshot` | The month has at least one snapshot |
| `payout_approved` | A payout run of the month is approved or paid |
| `paid` | The approved run is paid |

### GET /api/months/{month_key}/overview

Response: `{"snapshots": [...], "policies": [...], "runs": [...], "plans": [...], "log": [...]}`, the rows of `input_snapshot`, `policy`, `payout_run`, `exposure_plan` and `decision_log` for the month (the log in reverse chronological order).

## 4. Recommender and data

### POST /api/world/{month_key}/simulate (Analyst)

Simulates the month and writes it into the six sources, following the month's approved plan if any, and stores the summary in the application table `month_simulation`. No body.

Errors: 404 when the month is outside the horizon; 409 when the month is closed, is already simulated, or the previous month has not been loaded through the ETL.

Response (impressions and views are absolute counts per segment `NEW`, `T1`, `T2`, `T3`):

```json
{"rows": {"creator": 104, "contract": 104, "contract_update": 70, "video_catalog": 15900, "...": 0},
 "creators": {"NEW": 445, "T1": 150, "T2": 640, "T3": 1300},
 "organic_impressions": {"NEW": 0, "T1": 0, "T2": 0, "T3": 0},
 "impressions": {"...": 0}, "organic_views": {"...": 0}, "views": {"...": 0},
 "multipliers": {"NEW": 1.0, "T1": 1.0, "T2": 1.0, "T3": 1.0},
 "qualified_views": 580000000, "joined": 117}
```

(The numbers above are illustrative of the shape only.) `creators` counts the active creators of the month per segment; `joined` is the number of new creators who joined during the month, so the new creators at month start are `creators.NEW − joined`.

### GET /api/world/{month_key}/summary

Returns the summary stored by the simulation of the month, in the shape above, so that the Recommender page can show it after the run. Error 404 when the month has not run.

### POST /api/etl/{month_key} (Analyst)

Runs one ETL batch as of the month's cut-off (noon UTC three days after month end). No body. Response:

```json
{"as_of": "2026-07-03T12:00:00Z",
 "counts": {"video_daily_stats": {"raw": 60000, "rejected": 3, "core": 59997}, "...": {}}}
```

`counts` holds, per source table, the rows copied (`raw`), set aside (`rejected`) and loaded (`core`) by this batch.

### GET /api/etl/{month_key}/layers

Response:

```json
{"batches": [{"batch_id": "ETL-202607031200-1", "as_of": "...", "table_name": "creator", "layer": "raw", "row_count": 2530}],
 "rejects": [{"source_table": "impression_daily", "rule_id": "NO_CREATOR", "rows": 3}]}
```

`batches` lists the counts of every batch run with the month's cut-off; `rejects` lists the unresolved rejected rows of all months by source table and rule.

### POST /api/snapshots (Analyst)

Body: `{"month_key": 202606}`. Builds the month's marts as known at the cut-off τ (Q1, Q2), runs the six checks of the quality gate (Q9) with the latest version of the business limits, and records the snapshot and that version (`dq_rule_version`). `dq_report` lists the checks in the order 1 to 6 (`DQ_NO_CREATOR`, `DQ_LAYERS`, `DQ_UNMAPPED`, `DQ_BUDGET`, `DQ_PENDING`, `DQ_RUN_DUPLICATE`); for `DQ_BUDGET`, `details` holds the measured fund, reserve and last month's fund, from which the page shows the reserve and the change of the fund. Error 409 when the month is closed. Response:

```json
{"snapshot_id": "SNAP-202606-01", "month_key": 202606, "audit_as_of": "2026-07-03T12:00:00Z", "dq_passed": true,
 "dq_report": [{"check_id": "DQ_BUDGET", "check_name": "Reasonable budget", "target_table": "fact_fund_budget_month",
                "metric_value": 0.0, "threshold": 0.0, "status": "PASS", "details": "..."}],
 "dq_rule_version": 1}
```

### GET /api/dq-rules and POST /api/dq-rules (Approver or Finance)

The limits of the three business checks of the gate, as immutable versions. Body of the POST (all required): `unmapped_max_share` (0 to 1, check 3), `reserve_max_ratio` (0 to 1, check 4), `fund_change_max_ratio` (≥ 0, check 4), `pending_max_share` (0 to 1, check 5). Response `{"version": 2}`; the Analyst receives HTTP 403. The checks 1, 2 and 6 are technical and have fixed limits.

## 5. Policies

### GET /api/policies?month={month_key}

Response: the policy rows (all months when `month` is omitted), ordered by month, policy and version. Each row has every column of the `policy` table, including the generated `distributable_vnd`.

### POST /api/policies (Analyst)

Saves a new version of the month's policy. Body (all fields required):

| Field | Type and range | Meaning |
| --- | --- | --- |
| `month_key` | integer | Month of the policy |
| `fund_vnd` | number > 0 | Monthly fund |
| `reserve_ratio` | 0 to 1 | Reserve held back for late fraud |
| `floor_ratio` | 0 to 1 | Floor as a share of the mean pay of the last three months |
| `min_videos` | integer ≥ 0 | Videos in the month to be protected |
| `category_rules` | list of `{category, reference, ratio}`, two different categories, ratio > 0 | Priority rules r_category ≥ ratio × r_reference; may be empty |
| `rpm_min_vnd` | ≥ 0 | Minimum rate per 1,000 views |
| `bonus_max_ratio` | 0 to 1 | Largest engagement bonus |
| `cr_low_ratio`, `cr_high_ratio` | 0 to 1, low < high | Completion range mapped to the bonus |
| `topup_tolerance` | 0 to 1 | Stage-2 tolerance ε |
| `psi_t1`, `psi_t2`, `psi_t3` | 0 to 1 | Lower band ψ_s per tier |
| `upper_band_t1`, `upper_band_t2`, `upper_band_t3` | ≥ 1 | Upper band u_s per tier |
| `min_share_t1`, `min_share_t2`, `min_share_t3` | 0 to 1, default 0 | Minimum share σ_s of all traffic per tier |
| `d_min` | ≥ 0 | Impressions per NEW creator; the Plan LP uses s_new = d_min × N_NEW / T |

Response: `{"policy_id": "POL-202606", "version": 2}`. Error 422 when `cr_low_ratio ≥ cr_high_ratio` or a field is out of range.

### Trials (Analyst)

A trial solves a model with a stored policy version whose fields are partly overridden. A trial writes nothing: it creates no payout run, plan, policy version or warehouse row, and therefore cannot be submitted, approved, exported or paid. The body names the base policy version and an optional `overrides` object; the merged policy is validated exactly as `POST /api/policies` validates a new version. Errors: 403 for a user who is not the Analyst; 404 for an unknown snapshot or policy; 409 when the month is closed; 422 for a field outside the trial's field list, a value out of range, `cr_low_ratio ≥ cr_high_ratio` or an invalid priority rule.

#### POST /api/trials/pay

Body: `{"snapshot_id": "SNAP-202606-01", "policy_id": "POL-202606", "policy_version": 1, "overrides": {"floor_ratio": 0.85}}`. The overrides may contain the Pay fields `fund_vnd`, `reserve_ratio`, `floor_ratio`, `min_videos`, `category_rules`, `rpm_min_vnd`, `bonus_max_ratio`, `cr_low_ratio`, `cr_high_ratio` and `topup_tolerance`; the distributable amount is recomputed as fund × (1 − reserve). The endpoint loads the snapshot inputs with the merged policy and solves the Pay LP only. Response:

| Field | Meaning |
| --- | --- |
| `solver_status` | `OPTIMAL` or `INFEASIBLE`; `null` when the floors exceed the budget |
| `budget_vnd`, `reserve_in_vnd` | Budget B of the trial and the reserve carried in from last month |
| `error` | Reason why no split exists (floors above the budget, or no feasible rates); otherwise `null` |
| `kpis` | The eleven KPIs of Q4 (see `GET /api/months/{month_key}/compare`); `null` when `error` is set |
| `rates` | Per category: `category`, `last_month_rpm`, `trial_rpm` |

With no overrides, the KPIs and rates equal those of the official Pay LP run on the same snapshot and policy version.

#### POST /api/trials/plan

Body: `{"month_key": 202606, "policy_id": "POL-202606", "policy_version": 1, "overrides": {"d_min": 400000, "psi_t2": 0.85}}`. The overrides may contain `fund_vnd`, `reserve_ratio`, `floor_ratio`, `d_min`, `psi_t1..t3`, `upper_band_t1..t3` and `min_share_t1..t3`. The endpoint solves the Plan LP with the merged policy and returns one row in the shape of `POST /api/exposure/sweep` (`s_new`, `psi`, `feasible`, `impressions`, `watch_time`, `forecast_topup`, `change`) plus `s_new_max` and `budget_vnd` (the budget B of the trial). Error 409 when the month has no baseline.

## 6. Payout runs

### POST /api/runs (Analyst)

Body: `{"snapshot_id": "SNAP-202606-01", "policy_id": "POL-202606", "policy_version": 1}`. Runs the Pay LP and the two baselines on the snapshot. Response: `{"run_ids": ["RUN-202606-001", "RUN-202606-002", "RUN-202606-003"]}`, in the order DSS (`DSS_LP`), B2 (`B2_UNIFORM`), B1 (`B1_KEEP_RPM`). Error 404 for an unknown snapshot or policy; 409 when the snapshot's month is closed.

### GET /api/runs?month={month_key}

Run registry. Each row: `run_id`, `month_key`, `scenario`, `solver_status`, `status`, `snapshot_id`, `policy_id`, `policy_version`, `solve_time_ms`, `adjustment_total_vnd`, `created_by`, `created_at`, `decided_by`, `decided_at`, `paid_by`, `paid_at`.

### GET /api/months/{month_key}/compare

Compares the month's feasible runs. Response:

| Key | Content |
| --- | --- |
| `runs` | `run_id`, `scenario`, `status`, `solver_status`, `snapshot_id`, `policy_id`, `policy_version` |
| `kpis` | Q5: `kpi_name`, `run_id`, `value` for the eleven KPIs `budget_accuracy`, `merit_share`, `floor_violations`, `protected_creators`, `creators_paid`, `category_rules_broken`, `max_rpm_change` (largest change up or down), `max_rate_cut`, `max_rate_rise`, `total_topup_vnd` and `creators_topped_up` |
| `rpm` | Q5: `category_code`, `run_id`, `rpm_prev_vnd`, `rpm_vnd`, `rpm_change`, and the weighted views `weighted_qviews_k` of the run and `weighted_qviews_prev_k` of last month's approved run (thousands), so that a rate change can be read against the change in views |
| `income` | Q6: per run and tier, and per run and dominant category: `creators`, `median_change`, `p10_change`, `below_floor` |

### GET /api/runs/{run_id}/creators?limit=200

Creators of the run, largest payout first: `creator_id`, `tier_at_start`, `dominant_category_code`, `is_protected`, `payout_gross_vnd`, `payout_prev_vnd`, `change_ratio`.

### GET /api/runs/{run_id}/creators/{creator_id}

Explanation of one payout (Q7), one row per category: `category_code`, `gross_qviews`, `invalid_qviews`, `held_qviews`, `blocked_qviews`, `released_qviews`, `net_qviews_k`, `completion_ratio`, `engagement_bonus_ratio`, `weighted_qviews_k`, `rpm_vnd`, `merit_vnd_exact`, and the creator-level `topup_vnd_exact`, `topup_reason`, `audit_adjustment_vnd`, `payout_gross_vnd`, `payout_net_vnd`, `payout_prev_vnd`, `is_protected`, `floor_vnd` (F_i) and `payout_avg3_vnd` (the mean pay of the paid months among the last three, the base of the floor). Error 404 for an unknown run.

### POST /api/runs/{run_id}/rerun

Recomputes the run from its snapshot and policy version without saving anything. Response: `{"run_id": "RUN-202605-001", "matches": true, "creators": 2530, "max_diff_vnd": 0}`. Error 404 for an unknown run.

### POST /api/runs/{run_id}/seek-floor

Body: `{"max_topup_vnd": 50000000}` (≥ 0). Solves the Pay LP on the run's snapshot and policy with the floors scaled to other ratios and returns the highest floor ratio, found by bisection between 0 and 1, whose minimal top-up stays within the limit: `floor_ratio`, `current_floor_ratio`, `topup_vnd`, `max_rate_cut` and `rates`; `null` when even a floor of 0 needs more top-up. Error 404 for an unknown run.

### POST /api/runs/{run_id}/seek-fund

Body: `{"max_rate_cut": 0.15}` (0 to 1). Returns the smallest budget, found by bisection up to twice the run's budget, for which no category rate falls by more than the given share against last month's approved rates: `budget_vnd`, `current_budget_vnd`, `topup_vnd`, `max_rate_cut` and `rates`; `null` when twice the budget is not enough. Error 404 for an unknown run.

### POST /api/runs/{run_id}/pay (Finance)

Pays an approved run: writes the payslips of the period into the Finance source table `creator_payout` (replacing earlier rows of the period) and moves the run to `PAID`. Response: `{"run_id": "...", "status": "PAID", "payslips": 2390, "period": "2026-06"}`. Errors: 403 when the user is not Finance; 404 for an unknown run; 409 when the run is not approved.

### GET /api/runs/{run_id}/export

The payout file of an approved or paid run as CSV (`text/csv`, file name `<run_id>.csv`), one line per creator with a positive net amount: `creator_id`, `handle`, `payout_method`, `payout_gross_vnd`, `topup_vnd` (rounded to whole VND), `audit_adjustment_vnd`, `payout_net_vnd` (Q11). Error 409 when the run is neither approved nor paid.

## 7. Decisions

### POST /api/decisions/{object_type}/{object_id}/{action}

`object_type` is `runs` or `plans`; `action` is `submit`, `approve` or `reject`. Body: `{"comment": ""}` (optional text, stored in the decision log). The user interface requires a non-empty comment for a rejection, so that the reason is recorded. Requires `X-User`. Response: `{"run_id": "...", "status": "SUBMITTED"}` (or `plan_id`).

| Error | Cause |
| --- | --- |
| 401 | Unknown user |
| 404 | Unknown object type or action, or unknown object |
| 403 | Approve or reject by a user who is not the Approver; decision on one's own item |
| 409 | Submit by someone other than the creator or of a non-draft item; decision on an item that is not submitted; approval of an infeasible result; approval of a run whose snapshot failed the quality gate; a second approval in the same month |

Approving a payout run also writes its settlement ledger in the warehouse.

## 8. Models and plans

### GET /api/models

The model base and directory: a list of four objects (`Pay LP`, `B1 keep rates`, `B2 uniform scaling`, `Plan LP`), each with `name`, `slide`, `used_in`, `decisions`, `objective`, `constraints`, `inputs`, `parameters`, `outputs`, and for the Plan LP `model_management` (the questions it answers).

The baseline, both sweeps, `POST /api/exposure/plans` and `POST /api/trials/plan` accept an optional `total_impressions_m` (> 0) that replaces the capacity forecast T for that calculation; a stored plan keeps the T it used.

### GET /api/exposure/{month_key}/baseline?policy_id=POL-202606&policy_version=1

Plan inputs (Q13): one row per segment of the previous month with `segment_code`, `last_impressions_m` (L_s), `watch_s_per_impression` (w_s), `pay_vnd_per_impression` (p_s), `total_impressions_m` (T of `month_key`) `s_new_max` under the per-tier bands and share floors of the given policy version, `new_creators` (N_NEW at month start) and the derived `s_new` = d_min × N_NEW / T. The segment mart of the previous month is built on first use from that month's approved run. Error 409 when the previous month has no approved run or the month has no capacity forecast.

### POST /api/exposure/plans (Analyst)

Body: `{"month_key": 202606, "policy_id": "POL-202606", "policy_version": 1}`. Solves the Plan LP with the policy's bands and the derived s_new, within the budget B_t (fund × (1 − ρ) plus last month's reserve), and stores the plan. Response:

```json
{"plan_id": "EXP-202606-01", "solver_status": "OPTIMAL",
 "impressions_m": {"NEW": 166.4, "T1": 831.0, "T2": 425.7, "T3": 241.2},
 "watch_time_s": 38500000000.0, "forecast_topup_vnd": 52000000.0,
 "total_impressions_m": 1664.3, "s_new_max": 0.311}
```

(Values illustrative.) An infeasible plan is stored with `solver_status` `INFEASIBLE` and empty results. Error 409 as for the baseline, and when the month is closed.

### GET /api/exposure/{month_key}/plans

Response: `{"plans": [...], "segments": [...]}`: the `exposure_plan` rows of the month, and for each plan its segment rows (`plan_id`, `segment_code`, `last_impressions_m`, `planned_impressions_m`, `change_ratio`, `is_at_lower_band`, `is_at_upper_band`, `forecast_watch_time_s`, `last_pay_vnd`, `forecast_pay_vnd`, `forecast_topup_vnd`, `topup_risk`).

### GET /api/exposure/{month_key}/review

Plan against actual (Q14), one row per segment: `segment_code`, `planned_m`, `delivered_m`, `delivery_gap`, `forecast_pay_vnd`, `actual_pay_vnd`, `forecast_error`, `forecast_topup_vnd` (the plan's forecast top-up) and `actual_topup_vnd` (the top-up of the approved run). Error 409 when the month has no approved plan.

### POST /api/exposure/sweep

Body: the plan reference (`month_key`, `policy_id`, `policy_version`) plus `s_new_values` (1 to 200 values) and `psi_values` (1 to 50 values; a number applies to every tier, `null` keeps the policy's ψ per tier). Response: one object per pair, ψ-major:

```json
[{"s_new": 0.10, "psi": 0.8, "feasible": true,
  "impressions": {"NEW": 166.4, "T1": 831.0, "T2": 425.7, "T3": 241.2},
  "watch_time": 38500.0, "forecast_topup": 52000000.0,
  "change": {"NEW": 0.05, "T1": 0.2, "T2": -0.2, "T3": -0.2}}]
```

For an infeasible pair, `impressions`, `watch_time`, `forecast_topup` and `change` are `null`.

### POST /api/exposure/budget-sweep

Body: plan reference plus `s_new` (0 to 1) and `factors` (1 to 50 multipliers of the month's budget). Response: one plan row per factor with `factor`, `budget_vnd`, `feasible` and `watch_time`.

### GET /api/analytics

Response: a list of `{"name", "title"}` for `Q10` (Tier-1 churn in the quarter ending this month), `Q15` (new creators who joined two months before this month), `X1` (recommender experiment), `X2` (traffic concentration), `X4` (viewing quality by device and app version), `X5` (payout by province name of the approved run), `X6` (data freshness per source for the events of the month, measured against the cut-off of the batch that loaded them).

### GET /api/analytics/{name}?month={month_key}

Runs the analysis for the month and returns its rows (columns as defined in [dw-schema.md](../dw-schema.md) §5). Error 404 for an unknown name.
