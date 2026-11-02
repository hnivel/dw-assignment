# Data Warehouse Schema: Creator Resource Allocation DSS

**Version:** 1.2 (changelog at the end)

Full DDL, runnable: [dw-schema-ddl.sql](dw-schema-ddl.sql) (warehouse, 36 tables) and [dss-app-schema.sql](dss-app-schema.sql) (application database, 6 tables). This page explains the design in short.

---

## TL;DR

- **6 source databases**, each designed differently (naming, types, time zone, units, codes). The pipeline converts them into one standard form.
- **5 layers:** `raw` (copy of source tables) → `stg` (cleaned) → `dim`/`fact` (core) → `mart` (monthly inputs for the DSS) → `dss` (plans, runs, results).
- **One ID per thing:** creator = `CR000123`, video = `v000123456`, everywhere.
- **No updates in place:** a changed row is inserted again with a higher `_version`, and readers take the latest one.
- **Two databases:** a column store for the warehouse (large scans, append-only) and a relational database for the application's own records (policies, plans, runs, approvals), which need transactions and unique constraints (§6).

---

## 1. Sources

Every team keeps its data in its own database. The pipeline reads their tables with SQL (full read for small tables, incremental by `updated_at` or by id for large ones).

| # | Source | Database | Tables | What is different |
| --- | --- | --- | --- | --- |
| S1 | Video Analytics | PostgreSQL | `video_catalog`, `play_events`, `video_daily_stats` | Time as `BIGINT` epoch ms UTC; duration in **seconds**; completion in **%** (0 to 100); duplicate events (no unique key); creator id is CRM's number `123` |
| S2 | Content Distribution | MySQL | `impression`, `quota_applied_daily`, `capacity_forecast` | camelCase columns; `DATETIME` in Vietnam time; model info in a `JSON` column; video id `V000123456` (upper case); **no creator id**; surface `FOR_YOU` vs S1 `foryou`; segment `tier_1` |
| S3 | Trust & Safety | PostgreSQL | `AuditResults`, `AccountActions`, `AuditCapacity` | PascalCase columns; `TIMESTAMP` without zone (Vietnam time); traffic day as `INT` `20260901`; verdict `OK/SUSPICIOUS/BANNED`; invalid traffic in **%**; creator id `cr_000123`; a corrected audit is a **new row** (`Revision` 2, 3...) |
| S4 | Creator CRM | MySQL | `creator`, `contract` | Rows updated in place (history must be built by the warehouse); tier `Gold/Silver/Bronze`; status `ENDED`; free-text province and country; gender `M/Nam/F/Nữ`; `1900-01-01` = unknown birth date |
| S5 | Finance | MySQL (legacy) | `creator_payout`, `fund_budget` | Period and dates stored as `VARCHAR` (`2026-09`, `dd/MM/yyyy`); reserve `4` meaning 4%; corrections overwrite the month |
| S6 | Reference | PostgreSQL | `category_mapping`, `holiday_calendar`, `province_mapping`, `country_mapping` | Maintained by hand: extra spaces, mixed case |

Column lists of each source: Appendix A.

---

## 2. Cleaning rules (staging)

| Problem | Example | Rule |
| --- | --- | --- |
| Creator id | `123`, `cr_000123`, `CR000123` | → `CR000123`; every seen id is stored in `map_creator_identity` |
| Video id | `v000123456`, `V000123456` | → lower case |
| Impression has no creator | S2 | Look up the creator through the video |
| Video not known yet | Impression or play of a video not yet in `dim_video` | Do not load it into core; put it in `stg_rejected` with `rule_id = 'NO_CREATOR'` and retry on the next run |
| Time | epoch ms, Vietnam-time `DATETIME`/`TIMESTAMP`, `INT` 20260901, text `dd/MM/yyyy` | Store time in UTC (`_at`), day in Vietnam time (`_date`) |
| Units | seconds, % | → milliseconds, ratio 0 to 1 |
| Codes | `Gold`, `OK`, `foryou`, `ENDED`, `tier_1` | → `T1`, `CLEAN`, `FOR_YOU`, `TERMINATED`, `T1` |
| Category | `101_v2`, `Education` | → `EDU`... via `map_category`; unknown → `GENERAL` (flagged) |
| Duplicates | same `event_id` twice | Keep one |
| Row history | CRM and Finance overwrite rows | Warehouse compares each read with the last one and stores a new version (`dim_creator` history) |
| Audit corrections | Revision 1, 2 | **Keep all** (needed to know what was known at payout time) |
| Text | Vietnamese in two encodings | Normalize to NFC |
| Bad rows | cannot parse | Move to `stg_rejected` with the reason, never drop silently |
| Recomputing a month | Category remapped; Finance re-sends a month | Rebuild the **whole month** and swap it in (replace the month partition), never upsert row by row: rows whose key changed or disappeared would otherwise stay |

---

## 3. Core tables

### Dimensions

| Table | One row per | Main columns |
| --- | --- | --- |
| `dim_date` | day | date, weekday, month, holiday, Tết flag, season index |
| `dim_month` | month | start, end, close date, data freeze time |
| `dim_creator` | creator **version** (history kept) | tier, contract status, joined date, province, manager, payout method, `valid_from`/`valid_to` |
| `dim_video` | video | creator, category, duration, published date, status |
| `dim_category`, `dim_segment`, `dim_surface`, `dim_audit_status`, `dim_viewer` | code | names and flags |
| `dim_creator_pii` | creator | display name, gender, birth year (restricted access) |
| `map_category`, `map_creator_identity` | source code | source value → standard value |

### Facts

| Table | One row per | Main measures | From |
| --- | --- | --- | --- |
| `fact_play_event` | play | watch time, completed, surface, device | S1 |
| `fact_impression_event` | impression | clicked, dwell time, slot, model version | S2 |
| `fact_video_daily` | video × day | views, qualified views, watch time, impressions, likes, shares | S1 + S2 |
| `fact_creator_category_daily` | creator × category × day | same, summed | from above |
| `fact_fraud_audit_version` | creator × day × revision | status, invalid-traffic ratio | S3 |
| `fact_account_action` | suspension / warning | from, to | S3 |
| `fact_finance_payout_month` | creator × month | gross, top-up, tax, net, payment status | S5 |
| `fact_fund_budget_month` | month | fund, reserve | S5 |
| `fact_exposure_delivered_daily` | segment × day | planned vs delivered impressions | S2 |
| `fact_capacity_forecast_month`, `fact_audit_capacity_month` | month | capacity | S2, S3 |

---

## 4. Marts and DSS tables

| Table | One row per | Used for |
| --- | --- | --- |
| `mart_creator_category_month` | creator × category × month | Payout input: gross, fraud, held, net views |
| `mart_creator_month` | creator × month | Tier at month start, suspended, videos, last payout |
| `mart_segment_month` | segment × month | Exposure input: impressions, watch time, payout per 1,000 impressions |
| `mart_dq_result` | check × run | Data-quality results |
| `dss_run_category_rpm`, `dss_run_creator_category`, `dss_run_creator_payout` | run × category, run × creator × category, run × creator | Payout solver results. Every solver run gets a **new** `run_id`; results are never re-written under an old one |
| `dss_exposure_plan_segment` | plan × segment | Exposure solver results |
| `dss_settlement_ledger` | creator × category × day paid | What was paid (views, rate, and G at payment time), for later corrections |
| `dss_kpi_result` | KPI value | All KPIs, one row each |

---

## 5. Queries

These queries show that the schema answers every question of the spec (Q1 to Q15) and supports new analyses without schema changes (X1 to X6). Parameters are written `{name:Type}`. Approval status lives in the application database (§6); the application passes the ids of approved runs and plans as parameters.

| ID | Question | Main tables |
| --- | --- | --- |
| Q1 | Monthly payout input per creator × category | `fact_creator_category_daily`, `fact_fraud_audit_version`, `dss_settlement_ledger` → `mart_creator_category_month` |
| Q2 | Monthly payout input per creator | `dim_creator`, `fact_fraud_audit_version`, `fact_finance_payout_month` → `mart_creator_month` (the audit adjustment comes from Q8 when the run is built) |
| Q3 | Solver input for one policy | marts, `dss_run_category_rpm` (+ policy values from the app database) |
| Q4 | KPIs of a payout run | `dss_run_*` → `dss_kpi_result` |
| Q5 | Compare runs | `dss_kpi_result`, `dss_run_category_rpm` |
| Q6 | Income change by tier and category | `dss_run_creator_payout` |
| Q7 | Explain one creator | marts, `dss_run_*` |
| Q8 | Audit adjustment | `dss_settlement_ledger`, `fact_fraud_audit_version` |
| Q9 | Data-quality gate | many → `mart_dq_result` |
| Q10 | Tier-1 churn per quarter | `dim_creator`, `dim_video` |
| Q11 | Export the payout file of an approved run | `dss_run_creator_payout`, `dim_creator` |
| Q12 | Segment baseline | `dim_creator`, `fact_creator_category_daily`, `dss_run_creator_payout` → `mart_segment_month` |
| Q13 | Exposure LP input and trade-off table | `mart_segment_month`, `dss_exposure_plan_segment` |
| Q14 | Exposure plan vs actual | `dss_exposure_plan_segment`, `dim_creator`, `fact_creator_category_daily`, `dss_run_creator_payout` |
| Q15 | New-creator cohort | `dim_creator`, `dim_video`, `fact_creator_category_daily`, `dss_run_creator_payout` |
| X1 to X6 | Extra analyses | see §5.3 |

### 5.1 Payout (Pay step)

**Q1. Monthly payout input per creator × category.** Fraud is applied day by day, using the audit as known at snapshot time τ. Days with no audit row are held. Days held in earlier months and audited since are released.

```sql
INSERT INTO mart_creator_category_month
    (snapshot_id, month_key, creator_id, category_code, videos_with_views, videos_published,
     raw_views, gross_qviews, invalid_qviews, held_qviews, blocked_qviews, net_qviews, released_qviews,
     completion_weighted_sum, watch_ms, qualified_watch_ms, impressions, clicks, likes, comments, shares, _version)
WITH
audit AS (
    SELECT creator_id, traffic_date,
           argMax(account_status, (recorded_at, revision))        AS status,
           argMax(invalid_traffic_ratio, (recorded_at, revision)) AS ivt
    FROM fact_fraud_audit_version
    WHERE recorded_at <= {tau:DateTime64(3)}
    GROUP BY creator_id, traffic_date
),
this_month AS (
    SELECT d.creator_id AS creator_id, d.category_code AS category_code,
           sum(d.raw_views)                                                         AS raw_views,
           sum(d.qualified_views)                                                   AS gross_qviews,
           sumIf(toDecimal64(d.qualified_views, 0) * a.ivt, a.status IN ('CLEAN', 'FLAGGED'))       AS invalid_qviews,
           sumIf(d.qualified_views, a.status = '')                                  AS held_qviews,
           sumIf(d.qualified_views, a.status = 'SUSPENDED')                         AS blocked_qviews,
           sumIf(toDecimal64(d.qualified_views, 0) * (1 - a.ivt), a.status IN ('CLEAN', 'FLAGGED')) AS net_qviews,
           sum(d.completion_weighted_sum)  AS completion_weighted_sum,
           sum(d.watch_ms)                 AS watch_ms,
           sum(d.qualified_watch_ms)       AS qualified_watch_ms,
           sum(d.impressions)              AS impressions,
           sum(d.clicks)                   AS clicks,
           sum(d.likes)                    AS likes,
           sum(d.comments)                 AS comments,
           sum(d.shares)                   AS shares
    FROM fact_creator_category_daily AS d FINAL
    LEFT JOIN audit AS a ON a.creator_id = d.creator_id AND a.traffic_date = d.date
    WHERE d.date BETWEEN {month_start:Date} AND {month_end:Date}
    GROUP BY d.creator_id, d.category_code
),
held_days AS (
    SELECT creator_id, category_code, traffic_date
    FROM dss_settlement_ledger
    WHERE traffic_date < {month_start:Date}
    GROUP BY creator_id, category_code, traffic_date
    HAVING argMax(settlement_type, recorded_at) = 'HELD'
),
released AS (
    SELECT h.creator_id AS creator_id, h.category_code AS category_code,
           sum(toDecimal64(d.qualified_views, 0) * (1 - a.ivt)) AS released_qviews
    FROM held_days AS h
    INNER JOIN fact_creator_category_daily AS d FINAL
        ON d.creator_id = h.creator_id AND d.category_code = h.category_code AND d.date = h.traffic_date
    INNER JOIN audit AS a ON a.creator_id = h.creator_id AND a.traffic_date = h.traffic_date
    WHERE a.status IN ('CLEAN', 'FLAGGED')
    GROUP BY h.creator_id, h.category_code
),
videos AS (
    SELECT creator_id, category_code,
           countIf(published_date BETWEEN {month_start:Date} AND {month_end:Date}) AS videos_published
    FROM dim_video FINAL
    GROUP BY creator_id, category_code
),
with_views AS (
    SELECT creator_id, category_code, uniqExact(video_id) AS videos_with_views
    FROM fact_video_daily FINAL
    WHERE date BETWEEN {month_start:Date} AND {month_end:Date} AND raw_views > 0
    GROUP BY creator_id, category_code
)
SELECT {snapshot_id:String}, toYYYYMM({month_start:Date}), creator_id, category_code,
       w.videos_with_views, v.videos_published,
       t.raw_views, t.gross_qviews, t.invalid_qviews, t.held_qviews, t.blocked_qviews, t.net_qviews,
       r.released_qviews,
       t.completion_weighted_sum, t.watch_ms, t.qualified_watch_ms, t.impressions, t.clicks,
       t.likes, t.comments, t.shares,
       toUInt64(toUnixTimestamp64Milli(now64(3)))
FROM this_month AS t
FULL OUTER JOIN released AS r USING (creator_id, category_code)
LEFT JOIN videos AS v USING (creator_id, category_code)
LEFT JOIN with_views AS w USING (creator_id, category_code)
SETTINGS join_use_nulls = 0;
```

**Q2. Monthly payout input per creator.** Uses the creator version valid at month start (or the first version in the month for creators who joined mid-month).

```sql
INSERT INTO mart_creator_month
    (snapshot_id, month_key, creator_id, creator_valid_from, tier_at_start, contract_status_at_start,
     joined_date, tenure_days_at_start, is_suspended, clean_days, flagged_days, suspended_days, pending_days,
     videos_published, active_days, categories_count, dominant_category_code, gross_qviews, net_qviews_k,
     impressions, qualified_watch_ms, payout_prev_vnd, topup_prev_vnd, carry_in_vnd, _version)
WITH
version_at_start AS (
    SELECT creator_id,
           min(valid_from)                     AS creator_valid_from,
           argMin(tier, valid_from)            AS tier_at_start,
           argMin(contract_status, valid_from) AS contract_status_at_start,
           argMin(joined_date, valid_from)     AS joined_date
    FROM dim_creator FINAL
    WHERE valid_from <= {month_end:Date} AND valid_to > {month_start:Date}
    GROUP BY creator_id
),
audit AS (
    SELECT creator_id, traffic_date, argMax(account_status, (recorded_at, revision)) AS status
    FROM fact_fraud_audit_version
    WHERE recorded_at <= {tau:DateTime64(3)}
      AND traffic_date BETWEEN {month_start:Date} AND {month_end:Date}
    GROUP BY creator_id, traffic_date
),
audit_days AS (
    SELECT creator_id,
           countIf(status = 'CLEAN')     AS clean_days,
           countIf(status = 'FLAGGED')   AS flagged_days,
           countIf(status = 'SUSPENDED') AS suspended_days
    FROM audit
    GROUP BY creator_id
),
activity AS (
    SELECT d.creator_id AS creator_id,
           uniqExact(d.date)                     AS active_days,
           uniqExactIf(d.date, a.status = '')    AS pending_days
    FROM fact_creator_category_daily AS d FINAL
    LEFT JOIN audit AS a ON a.creator_id = d.creator_id AND a.traffic_date = d.date
    WHERE d.date BETWEEN {month_start:Date} AND {month_end:Date} AND d.raw_views > 0
    GROUP BY d.creator_id
),
by_category AS (
    SELECT creator_id,
           sum(videos_published)                  AS videos_published,
           count()                                AS categories_count,
           argMax(category_code, net_qviews_k)    AS dominant_category_code,
           sum(gross_qviews)                      AS gross_qviews,
           sum(net_qviews_k)                      AS total_net_qviews_k,
           sum(impressions)                       AS impressions,
           sum(qualified_watch_ms)                AS qualified_watch_ms
    FROM mart_creator_category_month FINAL
    WHERE snapshot_id = {snapshot_id:String}
    GROUP BY creator_id
),
prev_payout AS (
    SELECT creator_id AS paid_creator_id, gross_payout_vnd, topup_vnd
    FROM fact_finance_payout_month FINAL
    WHERE month_key = {prev_month_key:UInt32}
),
prev_run AS (
    SELECT creator_id, carry_out_vnd
    FROM dss_run_creator_payout
    WHERE run_id = {prev_run_id:String}
)
SELECT {snapshot_id:String}, toYYYYMM({month_start:Date}), v.creator_id,
       v.creator_valid_from, v.tier_at_start, v.contract_status_at_start, v.joined_date,
       toUInt16(greatest(dateDiff('day', v.joined_date, {month_start:Date}), 0)),
       ad.suspended_days > 0, ad.clean_days, ad.flagged_days, ad.suspended_days, act.pending_days,
       c.videos_published, act.active_days, c.categories_count, c.dominant_category_code,
       c.gross_qviews, c.total_net_qviews_k, c.impressions, c.qualified_watch_ms,
       if(p.paid_creator_id = '', NULL, p.gross_payout_vnd),
       if(p.paid_creator_id = '', NULL, p.topup_vnd),
       pr.carry_out_vnd,
       toUInt64(toUnixTimestamp64Milli(now64(3)))
FROM version_at_start AS v
LEFT JOIN audit_days  AS ad  ON ad.creator_id = v.creator_id
LEFT JOIN activity    AS act ON act.creator_id = v.creator_id
LEFT JOIN by_category AS c   ON c.creator_id = v.creator_id
LEFT JOIN prev_payout AS p   ON p.paid_creator_id = v.creator_id
LEFT JOIN prev_run    AS pr  ON pr.creator_id = v.creator_id
SETTINGS join_use_nulls = 0;
```

**Q3. Solver input for one policy.** Engagement bonus, weighted views, eligibility, protection and floor per creator × category; then last month's approved RPM. Policy values come from the application database and are passed as parameters.

```sql
SELECT c.creator_id, c.category_code, c.net_qviews_k,
       {bonus_max:Float64} * least(greatest(
           (toFloat64(c.completion_ratio) - {cr_low:Float64}) / ({cr_high:Float64} - {cr_low:Float64}), 0), 1)
                                                                                          AS engagement_bonus_ratio,
       toFloat64(c.net_qviews_k) * (1 + engagement_bonus_ratio)                           AS weighted_qviews_k,
       m.contract_status_at_start = 'ACTIVE' AND NOT m.is_suspended                       AS is_eligible,
       is_eligible AND m.tier_at_start = 'T1' AND m.videos_published >= {min_videos:UInt16}
                   AND ifNull(m.payout_prev_vnd, 0) > 0                                   AS is_protected,
       if(is_protected, ceil({floor_ratio:Float64} * toFloat64(ifNull(m.payout_prev_vnd, 0))), NULL) AS floor_vnd
FROM mart_creator_category_month AS c FINAL
INNER JOIN mart_creator_month AS m FINAL
    ON m.snapshot_id = c.snapshot_id AND m.creator_id = c.creator_id
WHERE c.snapshot_id = {snapshot_id:String};

SELECT category_code, rpm_vnd AS rpm_prev_vnd
FROM dss_run_category_rpm
WHERE run_id = {prev_run_id:String};
```

**Q4. KPIs of a payout run.** Written in long format: one row per KPI, so a new KPI is a new array element, not a schema change.

```sql
INSERT INTO dss_kpi_result
SELECT 'PAYOUT_RUN', run_id, month_key, kv.1, 'ALL', 'ALL', kv.2, kv.3, now64(3)
FROM
(
    SELECT s.run_id AS run_id, s.month_key AS month_key, s.total_payout, s.total_topup,
           s.floor_violations, s.protected_creators, s.creators_paid,
           {distributable_vnd:Float64} AS distributable, c.edu_general_ratio, c.max_rpm_change
    FROM
    (
        SELECT run_id, any(month_key) AS month_key,
               toFloat64(sum(payout_gross_vnd))                                          AS total_payout,
               toFloat64(sum(topup_vnd_exact))                                           AS total_topup,
               countIf(is_protected AND payout_gross_vnd < ifNull(floor_vnd, 0))         AS floor_violations,
               countIf(is_protected)                                                     AS protected_creators,
               countIf(payout_gross_vnd > 0)                                             AS creators_paid
        FROM dss_run_creator_payout
        WHERE run_id = {run_id:String}
        GROUP BY run_id
    ) AS s
    INNER JOIN
    (
        SELECT run_id,
               toFloat64(maxIf(rpm_vnd, category_code = 'EDU'))
                 / toFloat64(maxIf(rpm_vnd, category_code = 'GENERAL'))                  AS edu_general_ratio,
               maxIf(abs(toFloat64(rpm_vnd) / toFloat64(rpm_prev_vnd) - 1), rpm_prev_vnd > 0) AS max_rpm_change
        FROM dss_run_category_rpm
        WHERE run_id = {run_id:String}
        GROUP BY run_id
    ) AS c ON c.run_id = s.run_id
)
ARRAY JOIN [
    ('budget_accuracy',    total_payout / distributable,        'ratio'),
    ('merit_share',        1 - total_topup / total_payout,      'ratio'),
    ('floor_violations',   toFloat64(floor_violations),         'count'),
    ('protected_creators', toFloat64(protected_creators),       'count'),
    ('creators_paid',      toFloat64(creators_paid),            'count'),
    ('edu_general_ratio',  edu_general_ratio,                   'ratio'),
    ('max_rpm_change',     max_rpm_change,                      'ratio')
] AS kv;
```

**Q5. Compare runs of a month** (KPI table, then RPM table). The application passes the run ids of the month and adds each run's scenario name.

```sql
SELECT kpi_name, object_id AS run_id, value
FROM dss_kpi_result
WHERE object_type = 'PAYOUT_RUN' AND object_id IN {run_ids:Array(String)} AND dimension_name = 'ALL'
ORDER BY kpi_name, run_id;

SELECT category_code, run_id, rpm_prev_vnd, rpm_vnd,
       round(toFloat64(rpm_vnd) / toFloat64(rpm_prev_vnd) - 1, 4) AS rpm_change
FROM dss_run_category_rpm
WHERE run_id IN {run_ids:Array(String)}
ORDER BY category_code, run_id;
```

**Q6. Income change by tier and by dominant category.**

```sql
SELECT p.run_id, p.tier_at_start, p.dominant_category_code,
       count()                                                             AS creators,
       quantileExact(0.5)(toFloat64(p.change_ratio))                       AS median_change,
       quantileExact(0.1)(toFloat64(p.change_ratio))                       AS p10_change,
       countIf(p.is_protected AND p.payout_gross_vnd < ifNull(p.floor_vnd, 0)) AS below_floor
FROM dss_run_creator_payout AS p
WHERE p.run_id IN {run_ids:Array(String)} AND p.is_eligible AND p.change_ratio IS NOT NULL
GROUP BY GROUPING SETS ((p.run_id, p.tier_at_start), (p.run_id, p.dominant_category_code))
ORDER BY p.run_id, p.tier_at_start, p.dominant_category_code;
```

**Q7. Explain one creator's payout.**

```sql
SELECT c.category_code,
       m.gross_qviews, m.invalid_qviews, m.held_qviews, m.blocked_qviews, m.released_qviews,
       m.net_qviews_k, m.completion_ratio,
       c.engagement_bonus_ratio, c.weighted_qviews_k, rpm.rpm_vnd, c.merit_vnd_exact,
       p.topup_vnd_exact, p.topup_reason, p.audit_adjustment_vnd,
       p.payout_gross_vnd, p.payout_net_vnd, p.payout_prev_vnd
FROM dss_run_creator_category AS c
INNER JOIN dss_run_category_rpm AS rpm ON rpm.run_id = c.run_id AND rpm.category_code = c.category_code
INNER JOIN dss_run_creator_payout AS p ON p.run_id = c.run_id AND p.creator_id = c.creator_id
LEFT JOIN mart_creator_category_month AS m FINAL
    ON m.snapshot_id = {snapshot_id:String} AND m.creator_id = c.creator_id AND m.category_code = c.category_code
WHERE c.run_id = {run_id:String} AND c.creator_id = {creator_id:String};
```

**Q8. Audit adjustment.** Days already paid whose audit changed after payment, settled at the rate of their first payment. Views are taken from the ledger (G at payment time), so later corrections of view counts do not leak into the adjustment.

```sql
WITH
audit AS (
    SELECT creator_id, traffic_date,
           argMax(account_status, (recorded_at, revision))        AS status,
           argMax(invalid_traffic_ratio, (recorded_at, revision)) AS ivt
    FROM fact_fraud_audit_version
    WHERE recorded_at <= {tau:DateTime64(3)} AND traffic_date < {month_start:Date}
    GROUP BY creator_id, traffic_date
),
paid AS (
    SELECT creator_id, category_code, traffic_date,
           sum(qviews_settled)                                                             AS paid_qviews,
           argMinIf(gross_qviews, recorded_at, settlement_type IN ('PAID', 'RELEASED'))    AS gross_at_payment,
           argMinIf(rate_vnd_per_k, recorded_at, settlement_type IN ('PAID', 'RELEASED'))  AS first_rate
    FROM dss_settlement_ledger
    WHERE traffic_date < {month_start:Date}
    GROUP BY creator_id, category_code, traffic_date
    HAVING countIf(settlement_type IN ('PAID', 'RELEASED')) > 0
)
SELECT p.creator_id,
       round(sum((if(a.status IN ('CLEAN', 'FLAGGED'), toDecimal64(p.gross_at_payment, 0) * (1 - a.ivt), 0)
                  - p.paid_qviews) / 1000 * ifNull(p.first_rate, 0)))                  AS audit_adjustment_vnd
FROM paid AS p
INNER JOIN audit AS a ON a.creator_id = p.creator_id AND a.traffic_date = p.traffic_date
GROUP BY p.creator_id
HAVING audit_adjustment_vnd != 0;
```

**Q9. Data-quality gate.** Each check is one `UNION ALL` branch; adding a check means adding a branch.

```sql
INSERT INTO mart_dq_result
    (check_date, checked_at, check_id, check_name, target_table, metric_value, threshold, status, details)
SELECT today(), now64(3), check_id, check_name, target_table, value, threshold,
       if(value > threshold, severity, 'PASS'), ''
FROM
(
    SELECT 'DQ_UNMAPPED' AS check_id, 'Share of views on unmapped categories' AS check_name,
           'fact_video_daily' AS target_table,
           toFloat64(sumIf(d.raw_views, v.is_category_fallback)) / greatest(sum(d.raw_views), 1) AS value,
           0.02 AS threshold, 'FAIL' AS severity
    FROM fact_video_daily AS d FINAL
    INNER JOIN dim_video AS v FINAL ON v.video_id = d.video_id
    WHERE d.date BETWEEN {month_start:Date} AND {month_end:Date}
    UNION ALL
    SELECT 'DQ_PENDING', 'Share of qualified views pending audit', 'mart_creator_category_month',
           toFloat64(sum(held_qviews)) / greatest(sum(gross_qviews), 1), 0.10, 'WARN'
    FROM mart_creator_category_month FINAL
    WHERE snapshot_id = {snapshot_id:String}
    UNION ALL
    SELECT 'DQ_VIEW_IDENTITY', 'Rows where gross != net + invalid + held + blocked', 'mart_creator_category_month',
           toFloat64(countIf(abs(toFloat64(gross_qviews) - toFloat64(net_qviews) - toFloat64(invalid_qviews)
                                 - held_qviews - blocked_qviews) >= 1)), 0, 'FAIL'
    FROM mart_creator_category_month FINAL
    WHERE snapshot_id = {snapshot_id:String}
    UNION ALL
    SELECT 'DQ_UNMATCHED_ID', 'Source creator ids with no canonical creator', 'map_creator_identity',
           toFloat64(countIf(NOT is_matched)), 0, 'FAIL'
    FROM map_creator_identity FINAL
    UNION ALL
    SELECT 'DQ_NO_CREATOR', 'Events waiting for their video (not yet in core)', 'stg_rejected',
           toFloat64(count()), 0, 'WARN'
    FROM stg_rejected
    WHERE rule_id = 'NO_CREATOR' AND _ingested_at >= {month_start:Date}
    UNION ALL
    SELECT 'DQ_RUN_DUPLICATE', 'Creators written twice in the same payout run', 'dss_run_creator_payout',
           toFloat64(count()), 0, 'FAIL'
    FROM (SELECT run_id, creator_id FROM dss_run_creator_payout GROUP BY run_id, creator_id HAVING count() > 1)

);
```

**Q10. Tier-1 churn per quarter.** Tier-1 at quarter start; churned if the contract is no longer active at quarter end or the creator published fewer than `n_min` videos in the last month.

```sql
WITH
t1_at_start AS (
    SELECT creator_id FROM dim_creator FINAL
    WHERE valid_from <= {quarter_start:Date} AND valid_to > {quarter_start:Date}
      AND tier = 'T1' AND contract_status = 'ACTIVE'
),
status_at_end AS (
    SELECT creator_id, contract_status FROM dim_creator FINAL
    WHERE valid_from <= {quarter_end:Date} AND valid_to > {quarter_end:Date}
),
videos_last_month AS (
    SELECT creator_id, count() AS videos FROM dim_video FINAL
    WHERE published_date BETWEEN toStartOfMonth({quarter_end:Date}) AND {quarter_end:Date}
    GROUP BY creator_id
)
SELECT count()                                                                       AS t1_at_start,
       countIf(e.contract_status != 'ACTIVE' OR v.videos < {n_min:UInt16})           AS churned,
       churned / t1_at_start                                                         AS churn_rate
FROM t1_at_start AS s
LEFT JOIN status_at_end     AS e ON e.creator_id = s.creator_id
LEFT JOIN videos_last_month AS v ON v.creator_id = s.creator_id;
```

**Q11. Export the payout file of an approved run.** The approval itself is recorded in the application database; on approval the application also writes the run's PAID, HELD, RELEASED and ADJUSTED rows to `dss_settlement_ledger`.

```sql
SELECT p.creator_id, c.handle, c.payout_method, c.payout_provider,
       p.payout_gross_vnd, round(p.topup_vnd_exact) AS topup_vnd, p.audit_adjustment_vnd, p.payout_net_vnd
FROM dss_run_creator_payout AS p
INNER JOIN dim_creator AS c FINAL ON c.creator_id = p.creator_id
WHERE p.run_id = {run_id:String} AND p.payout_net_vnd > 0 AND c.is_current
ORDER BY p.creator_id;
```

### 5.2 Exposure (Plan and Review steps)

**Q12. Segment baseline.** Segment = NEW if tenure at month start is below the threshold, otherwise the tier at month start. Merit comes from the month's approved payout run (`run_id`).

```sql
INSERT INTO mart_segment_month
    (month_key, tenure_threshold_days, segment_code, creators, impressions, qualified_watch_ms, merit_vnd, _version)
WITH
segment AS (
    SELECT creator_id,
           if(dateDiff('day', argMin(joined_date, valid_from), {month_start:Date}) < {tenure_days:UInt16},
              'NEW', argMin(tier, valid_from)) AS segment_code
    FROM dim_creator FINAL
    WHERE valid_from <= {month_end:Date} AND valid_to > {month_start:Date}
    GROUP BY creator_id
),
traffic AS (
    SELECT creator_id, sum(impressions) AS impressions, sum(qualified_watch_ms) AS qualified_watch_ms
    FROM fact_creator_category_daily FINAL
    WHERE date BETWEEN {month_start:Date} AND {month_end:Date}
    GROUP BY creator_id
),
merit AS (
    SELECT creator_id, sum(merit_vnd_exact) AS merit_vnd
    FROM dss_run_creator_payout
    WHERE run_id = {run_id:String}
    GROUP BY creator_id
)
SELECT toYYYYMM({month_start:Date}), {tenure_days:UInt16}, s.segment_code,
       countIf(t.impressions > 0), sum(t.impressions), sum(t.qualified_watch_ms), round(sum(m.merit_vnd)),
       toUInt64(toUnixTimestamp64Milli(now64(3)))
FROM segment AS s
LEFT JOIN traffic AS t ON t.creator_id = s.creator_id
LEFT JOIN merit   AS m ON m.creator_id = s.creator_id
GROUP BY s.segment_code;
```

**Q13. Exposure LP input, then the trade-off table of solved plans.** The first query returns $x^0_g$, $w_g$, $p_g$ and the maximum feasible NEW share for a given $\psi$. The second returns the segment rows of the plans of a month; plan parameters ($s_{new}$, $\psi$) come from the application database.

```sql
SELECT s.segment_code,
       s.impressions_k                                                        AS x0_k,
       s.watch_hours_per_k_impr                                               AS w,
       s.payout_vnd_per_k_impr                                                AS p,
       t.total_k,
       1 - {psi:Float64} * toFloat64(t.established_k) / toFloat64(t.total_k)  AS s_new_max
FROM mart_segment_month AS s FINAL
CROSS JOIN (
    SELECT sum(impressions_k) AS total_k, sumIf(impressions_k, segment_code != 'NEW') AS established_k
    FROM mart_segment_month FINAL
    WHERE month_key = {baseline_month_key:UInt32} AND tenure_threshold_days = {tenure_days:UInt16}
) AS t
WHERE s.month_key = {baseline_month_key:UInt32} AND s.tenure_threshold_days = {tenure_days:UInt16};

SELECT plan_id, segment_code, planned_impressions_k, multiplier, income_change_ratio,
       forecast_watch_hours, forecast_merit_vnd, forecast_topup_vnd, is_at_lower_band, is_at_upper_band
FROM dss_exposure_plan_segment
WHERE plan_id IN {plan_ids:Array(String)}
ORDER BY plan_id, segment_code;
```

**Q14. Exposure plan vs actual.** Segments are computed with the approved plan's tenure threshold; delivered traffic is the impressions of the month per segment, so plan and actual use the same segment definition. The application passes the approved plan and payout run of the month.

```sql
WITH
segment AS (
    SELECT creator_id,
           if(dateDiff('day', argMin(joined_date, valid_from), {month_start:Date}) < {tenure_days:UInt16},
              'NEW', argMin(tier, valid_from)) AS segment_code
    FROM dim_creator FINAL
    WHERE valid_from <= {month_end:Date} AND valid_to > {month_start:Date}
    GROUP BY creator_id
),
delivered AS (
    SELECT g.segment_code AS segment_code, sum(d.impressions) / 1000 AS delivered_k
    FROM fact_creator_category_daily AS d FINAL
    INNER JOIN segment AS g ON g.creator_id = d.creator_id
    WHERE d.date BETWEEN {month_start:Date} AND {month_end:Date}
    GROUP BY g.segment_code
),
actual_pay AS (
    SELECT g.segment_code AS segment_code, toFloat64(sum(p.merit_vnd_exact)) AS actual_merit_vnd
    FROM dss_run_creator_payout AS p
    INNER JOIN segment AS g ON g.creator_id = p.creator_id
    WHERE p.run_id = {run_id:String}
    GROUP BY g.segment_code
)
SELECT s.segment_code,
       toFloat64(s.planned_impressions_k)                                   AS planned_k,
       d.delivered_k,
       d.delivered_k / planned_k - 1                                        AS delivery_gap,
       toFloat64(s.forecast_merit_vnd)                                      AS forecast_merit_vnd,
       a.actual_merit_vnd,
       a.actual_merit_vnd / forecast_merit_vnd - 1                          AS forecast_error
FROM dss_exposure_plan_segment AS s
LEFT JOIN delivered  AS d ON d.segment_code = s.segment_code
LEFT JOIN actual_pay AS a ON a.segment_code = s.segment_code
WHERE s.plan_id = {plan_id:String}
ORDER BY s.segment_code;
```

**Q15. New-creator cohort.** For creators who joined in a period: traffic, videos and income in their first 90 days, and whether they reached the graduation bar in any month. `run_ids` are the approved payout runs.

```sql
WITH
cohort AS (
    SELECT creator_id, min(joined_date) AS cohort_joined_date
    FROM dim_creator FINAL
    WHERE joined_date BETWEEN {cohort_start:Date} AND {cohort_end:Date}
    GROUP BY creator_id
),
traffic AS (
    SELECT creator_id, toYYYYMM(date) AS month_key, sum(impressions) AS impressions
    FROM fact_creator_category_daily FINAL
    GROUP BY creator_id, month_key
),
videos AS (
    SELECT creator_id, toYYYYMM(published_date) AS month_key, count() AS videos
    FROM dim_video FINAL
    GROUP BY creator_id, month_key
),
income AS (
    SELECT creator_id, month_key, payout_gross_vnd
    FROM dss_run_creator_payout
    WHERE run_id IN {run_ids:Array(String)}
)
SELECT c.creator_id, c.cohort_joined_date,
       sum(t.impressions)                                                          AS impressions_90d,
       sum(v.videos)                                                               AS videos_90d,
       sum(i.payout_gross_vnd)                                                     AS income_90d,
       max(v.videos >= {n_min:UInt16} AND i.payout_gross_vnd >= {min_income_vnd:UInt64}) AS graduated
FROM cohort AS c
INNER JOIN traffic AS t ON t.creator_id = c.creator_id
LEFT JOIN videos  AS v ON v.creator_id = c.creator_id AND v.month_key = t.month_key
LEFT JOIN income  AS i ON i.creator_id = c.creator_id AND i.month_key = t.month_key
WHERE t.month_key <= toYYYYMM(addDays(c.cohort_joined_date, 90))
GROUP BY c.creator_id, c.cohort_joined_date
ORDER BY graduated DESC, income_90d DESC;
```

### 5.3 Extra analyses (no schema change needed)

**X1. Recommender experiment: click rate and dwell time by model version and test bucket.**

```sql
SELECT model_version, experiment_bucket,
       count()                              AS impressions,
       avg(toUInt8(is_clicked))             AS click_rate,
       quantileExact(0.5)(dwell_ms)         AS median_dwell_ms,
       uniqExact(creator_id)                AS creators_reached
FROM fact_impression_event FINAL
WHERE event_date BETWEEN {month_start:Date} AND {month_end:Date}
GROUP BY model_version, experiment_bucket
ORDER BY model_version, experiment_bucket;
```

**X2. Traffic concentration: share of the top 10% creators and Gini of impressions.**

```sql
WITH
per_creator AS (
    SELECT creator_id, toFloat64(sum(impressions)) AS impr
    FROM fact_creator_category_daily FINAL
    WHERE date BETWEEN {month_start:Date} AND {month_end:Date}
    GROUP BY creator_id
),
ranked AS (
    SELECT impr,
           row_number() OVER (ORDER BY impr DESC) AS rnk,
           count() OVER ()                        AS n,
           sum(impr) OVER ()                      AS total
    FROM per_creator
)
SELECT sumIf(impr, rnk <= ceil(n * 0.1)) / any(total)                          AS top10_share,
       2 * sum((n - rnk + 1) * impr) / (any(n) * any(total)) - (any(n) + 1) / any(n) AS gini
FROM ranked;
```

**X3. What-if: an engagement bonus based on likes and shares instead of completion rate.** Uses fields stored but not used by today's model.

```sql
SELECT creator_id, category_code,
       toFloat64(net_qviews_k)                                AS net_k,
       (likes + 2 * shares) / greatest(raw_views, 1)          AS engagement_rate,
       0.2 * least(engagement_rate / 0.05, 1)                 AS alt_bonus,
       net_k * (1 + alt_bonus)                                AS alt_weighted_qviews_k
FROM mart_creator_category_month FINAL
WHERE snapshot_id = {snapshot_id:String}
ORDER BY alt_weighted_qviews_k DESC
LIMIT 20;
```

**X4. Viewing quality by device and app version.**

```sql
SELECT device_type, intDiv(app_version_num, 100) AS app_minor_version,
       count()                       AS plays,
       avg(completion_ratio)         AS avg_completion,
       avg(toUInt8(is_qualified))    AS qualified_share
FROM fact_play_event FINAL
WHERE event_date BETWEEN {month_start:Date} AND {month_end:Date}
GROUP BY device_type, app_minor_version
ORDER BY plays DESC
LIMIT 20;
```

**X5. Payout by province** (regional view, using creator attributes not needed by the models).

```sql
SELECT c.province_code,
       count()                                          AS creators,
       sum(p.payout_gross_vnd)                          AS total_payout_vnd,
       quantileExact(0.5)(toFloat64(p.payout_gross_vnd)) AS median_payout_vnd
FROM dss_run_creator_payout AS p
INNER JOIN dim_creator AS c FINAL ON c.creator_id = p.creator_id
WHERE p.run_id = {run_id:String} AND c.is_current
GROUP BY c.province_code
ORDER BY total_payout_vnd DESC;
```

**X6. Data freshness: delay between an event and its arrival in the warehouse, per source.**

```sql
SELECT 'play_events' AS source,
       quantileExact(0.95)(dateDiff('minute', event_at, _ingested_at) / 60) AS p95_delay_hours
FROM fact_play_event FINAL
WHERE event_date >= today() - 7
UNION ALL
SELECT 'impressions', quantileExact(0.95)(dateDiff('minute', served_at, _ingested_at) / 60)
FROM fact_impression_event FINAL
WHERE event_date >= today() - 7
UNION ALL
SELECT 'fraud_audits', quantileExact(0.95)(dateDiff('minute', toDateTime(traffic_date), recorded_at) / 60)
FROM fact_fraud_audit_version
WHERE traffic_date >= today() - 30;
```

---

## 6. Application database

Records that people create, change and approve live in a relational database, not in the warehouse: they are few rows, change status often, and need a transaction plus a unique constraint ("one approved payout run per month") that the column store cannot enforce. Results with one row per creator stay in the warehouse, where the queries of §5 join them with the facts.

| Table | One row per | Used for |
| --- | --- | --- |
| `app_user` | demo user | Name and role (`ANALYST`, `HEAD_OF_ECOSYSTEM`, `FINANCE_CONTROLLER`) |
| `input_snapshot` | snapshot | Month, audit cut-off time τ, data-quality result |
| `payout_policy` | policy version | Payout parameters ($B$, $\rho$, $\varphi$, $n_{\min}$, $\mu$, $r_{\min}$, $\beta_{\max}$, $CR_0$, $CR_1$, $\varepsilon$); immutable |
| `payout_run` | payout run | Snapshot, policy, scenario (B1, B2, DSS), solver result, **status** and who decided |
| `exposure_plan` | exposure plan | Parameters ($s_{new}$, $\tau_{new}$, $\psi$, $\lambda^{\max}$), solver result, **status** and who decided |
| `decision_log` | status change | Who moved which run or plan from which status to which, and when |

Rules enforced by the database: one `APPROVED` payout run and one `APPROVED` exposure plan per month (partial unique index), and the person who decides is not the person who created (check constraint).

---

## Appendix A. Source columns

| Source table | Columns |
| --- | --- |
| S1 `video_catalog` | `video_id`, `owner_id` (int), `title`, `category_id` (legacy code), `duration_sec`, `upload_ts` (epoch ms), `visibility`, `lang`, `monetizable`, `removed_ts` |
| S1 `play_events` | `event_id`, `video_id`, `viewer_hash`, `event_ts` (epoch ms), `watch_ms`, `video_len_ms`, `autoplay`, `surface`, `device`, `app_ver`, `geo_country` |
| S1 `video_daily_stats` | `video_id`, `stat_date`, `views_total`, `views_5s`, `avg_watch_pct` (0 to 100), `watch_ms_total`, `likes`, `comments`, `shares`, `saves`, `follows_gained`, `updated_at` |
| S2 `impression` | `impressionId`, `requestId`, `videoId`, `viewerId`, `surface`, `slot`, `servedAt` (DATETIME, Vietnam time), `clicked`, `dwellMs`, `model` (JSON: name, version), `exp` (JSON: bucket) |
| S2 `quota_applied_daily` | `date`, `segment`, `planned_impr`, `delivered_impr`, `plan_ref` |
| S2 `capacity_forecast` | `month`, `surface`, `forecast_impr` |
| S3 `AuditResults` | `CaseId`, `CreatorRef`, `TrafficDate` (YYYYMMDD), `Verdict`, `IvtPct`, `FlaggedViews`, `Reason`, `Revision`, `AuditedAtLocal`, `Auditor` |
| S3 `AccountActions` | `CreatorRef`, `Action`, `EffectiveFromLocal`, `EffectiveToLocal`, `CaseId` |
| S3 `AuditCapacity` | `Month`, `CapacityCreatorDays` |
| S4 `creator` | `id`, `creator_code`, `handle`, `display_name` (PII), `gender` (PII), `birth_date` (PII), `province`, `country`, `joined_at`, `manager_email`, `payout_method`, `updated_at`, `is_deleted` |
| S4 `contract` | `contract_id`, `creator_id`, `tier_name`, `contract_type`, `status`, `start_date`, `end_date`, `primary_category`, `updated_at` |
| S5 `creator_payout` | `period`, `creator_code`, `gross_amount`, `topup_amount`, `adjustment_amount`, `pit_withheld`, `net_amount`, `payment_date` (VARCHAR dd/MM/yyyy), `payment_status`, `bank_ref`, `dss_run_ref`, `updated_at` |
| S5 `fund_budget` | `period`, `fund_amount`, `reserve_pct`, `approved_by`, `approved_on` |
| S6 `category_mapping` | `source_system`, `raw_code`, `std_category`, `valid_from`, `valid_to`, `note` |
| S6 `holiday_calendar` | `date`, `holiday_name`, `is_day_off`, `season_index` |
| S6 `province_mapping`, `country_mapping` | `raw_name`, standard code, standard name |

---

## Changelog

| Version | Date | Changes |
| --- | --- | --- |
| 1.0 | 2026-10-22 | First version: 6 source databases, cleaning rules, 40 tables, queries Q1 to Q15 and X1 to X6 |
| 1.1 | 2026-11-01 | **Fixes:** (a) events of a video not yet known stay in `stg_rejected` (`NO_CREATOR`) and are retried, instead of loading with an empty creator and being counted twice later; check `DQ_NO_CREATOR`. (b) `dss_settlement_ledger` stores `gross_qviews` at payment time and Q8 uses it, so later view corrections no longer change the audit adjustment. (c) Removed `segment_code` from `dss_run_creator_payout` (nothing filled it); Q14 computes segments with the approved plan's tenure threshold. (d) Q14 counts delivered traffic from `fact_impression_event` with the DSS segments. (e) Personal data (display name, gender, birth year) moved to `dim_creator_pii` with restricted access. (f) A recomputed month replaces the whole month partition; `fact_finance_payout_month` is partitioned by month. (g) X1, X4, X6 read event tables with `FINAL` (no duplicate counting). (h) Q1 and Q2 set `join_use_nulls = 0` so pending-audit detection does not depend on server settings. (i) Removed `audit_adjustment_vnd` from `mart_creator_month` (it was written as 0 and patched later); the adjustment comes from Q8 when the run is built. (j) Each solver run gets a new `run_id`; check `DQ_RUN_DUPLICATE`. (k) Audit revisions recorded at the same time are ordered by `revision`. 41 tables |
| 1.2 | 2026-11-02 | **Two databases.** Application records moved out of the warehouse into a relational database (§6): `dss_input_snapshot`, `dss_payout_policy`, `dss_exposure_plan`, `dss_payout_run` and `dss_decision_status_event` are replaced by `input_snapshot`, `payout_policy`, `exposure_plan`, `payout_run` (with a `status` column) and `decision_log` in `dss-app-schema.sql`. "One approved run per month" is now a unique index instead of a data-quality check (`DQ_ONE_APPROVAL` removed). Queries take the ids of approved runs and plans, and policy values, as parameters (Q2, Q3, Q4, Q5, Q6, Q7, Q12, Q13, Q14, Q15); Q11 only exports. Q14 counts delivered traffic from `fact_creator_category_daily` (same numbers, no event scan). Example queries removed from `dw-schema-ddl.sql` (they are in §5). Warehouse: 36 tables; application database: 6 tables |
