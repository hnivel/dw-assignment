# Data Management Subsystem

This document describes the data management subsystem of the Creator Resource Allocation Decision Support System (DSS), which is the key section of the course (slides 16 to 25). It explains the seven design ideas of slide 16 in depth and illustrates each with the worked examples that the automated tests reproduce. The physical schema (every table and column) is specified in [dw-schema.md](../dw-schema.md); the runnable DDL is [dw-schema-ddl.sql](../dw-schema-ddl.sql); the ETL is in [be/app/etl.py](../be/app/etl.py) and [be/app/etl_sql/](../be/app/etl_sql/).

## 1. Role of the subsystem

The two models of the DSS (the Plan LP before the month and the Pay LP after it, see [model-management.md](model-management.md)) need, every month, a small set of trustworthy numbers: qualified views per creator and category net of fraud, each creator's tier and segment at the start of the month, last month's pay, the audit corrections of earlier months, and impressions, watch time and pay per impression for each creator segment. These numbers originate in six operational databases owned by six teams, each designed differently and none designed for this purpose. The data management subsystem acquires the source data, cleans and integrates it, keeps its history, freezes the monthly model inputs, and refuses to let a payout be approved on data that failed its quality checks.

The design rests on seven ideas (slide 16):

| # | Idea | Slides | One-sentence summary |
| --- | --- | --- | --- |
| 1 | Sources | 17 | Six databases, six teams, six different designs, read as of a cut-off time. |
| 2 | Layers and cleaning | 18, 19 | raw → stg → core → mart → results; bad rows are kept with a reason and retried. |
| 3 | Star schema | 20, 21 | One central fact at creator × category × day with three dimensions. |
| 4 | Creator history | 22 | Every tier change and every graduation from NEW kept with validity dates (SCD Type 2). |
| 5 | As known at payout | 23 | Every audit revision kept with the time it was recorded, so any payout can be reproduced. |
| 6 | Storage | 24 | A column store for facts and results; a relational database for runs and approvals. |
| 7 | Quality gate | 25 | No approval without a passed data-quality check. |

![ETL flow from the six sources through raw, stg and core to the marts](diagrams/etl-flow.png)

*Figure 1. End-to-end data flow of one ETL batch and of the monthly snapshot.*

---

## 2. Idea 1: six sources, six designs (slide 17)

### 2.1 The sources

The platform is simulated by a world simulator ([simulation.md](simulation.md)) that writes each month's operational data into six real databases, with the timestamps the operational systems would give the rows. Three run on PostgreSQL and three on MySQL, as decided with the user (decision D1).

| # | Source | Engine and database | Tables | What is different |
| --- | --- | --- | --- | --- |
| S1 | Video Analytics | PostgreSQL `video_analytics` | `video_catalog`, `play_events`, `video_daily_stats` | Time as epoch milliseconds; duration in seconds; completion in percent; duplicate events; creator identified as `123`; legacy category codes |
| S2 | Content Distribution | MySQL `content_distribution` | `impression` (event sample), `impression_daily`, `capacity_forecast` | camelCase; Vietnam-time `DATETIME`; JSON columns; upper-case video identifier; no creator identifier |
| S3 | Trust & Safety | PostgreSQL `trust_safety` | `"AuditResults"` | PascalCase quoted names; day as `INT` `20260901`; verdict `OK`/`SUSPICIOUS`/`BANNED`; creator `cr_000123`; corrections are new rows (revision 2, 3) |
| S4 | Creator CRM | MySQL `creator_crm` | `creator`, `contract` | Rows overwritten (no history); tier `Gold`/`Silver`/`Bronze`; gender `M`/`Nam`/`F`/`Nữ`; `1900-01-01` = unknown birth date; free-text location |
| S5 | Finance | MySQL `finance` (legacy) | `creator_payout`, `fund_budget` | Dates as text `dd/MM/yyyy`; reserve `4` meaning 4%; corrections overwrite the month |
| S6 | Reference | PostgreSQL `reference` | `category_mapping`, `holiday_calendar`, `province_mapping`, `country_mapping` | Maintained by hand: extra spaces, mixed case, decomposed Unicode |

The heterogeneity is deliberate: it is what an integration layer must absorb in practice. Some examples of the same fact written differently: the creator `CR000123` appears as the integer `123` in S1 and S4, as `cr_000123` in S3 and as `CR000123` in S4 and S5; the video `v000000077` appears as `V000000077` in S2; the instant 14 February 2026 03:20 UTC appears as `1771039200000` in S1 and as `2026-02-14 10:20:00` (Vietnam time, no zone) in S2.

### 2.2 Acquisition

ClickHouse reads each source directly through a database engine (`src_video_analytics` uses the PostgreSQL engine, `src_creator_crm` the MySQL engine, and so on), recreated at the start of every batch from the connection settings in the environment. No intermediate files are produced.

Every batch runs **as of** a cut-off instant `as_of`. For month `m` the application uses noon UTC on the third day after month end (for February 2026: 3 March 2026, 12:00 UTC), the moment when most audits of the month are in. The acquisition rules are:

1. **As-of filter.** Only rows stamped at or before `as_of` are copied. Because the simulator writes rows that the operational systems would only produce later (an audit completed on 10 September is written when August is simulated, with `AuditedAtLocal` on 10 September), the filter is what lets the warehouse see the sources exactly as they were at the cut-off.
2. **Large tables: incremental over a 60-day look-back with an anti-join.** `play_events`, `video_daily_stats`, `impression`, `impression_daily` and `AuditResults` are read for timestamps in `(as_of − 60 days, as_of]`, excluding rows whose natural key and timestamp are already in `raw` within the same window. A late row for a past day (an audit revision, a corrected statistic) still arrives in the next batch, and no row is copied twice. The video catalog is read without a look-back limit (anti-join on `(video_id, updated_ts)`), because a fact whose video was never copied could never load.
3. **Small tables: full copy, skipped when unchanged.** CRM, Finance, capacity forecasts and reference tables are copied in full (subject to the as-of filter where they have a timestamp). The copy is skipped when the row count and the sum of row hashes equal those of the latest copy, so unchanged tables do not accumulate identical copies.

A batch therefore is idempotent: running it again with the same `as_of` copies nothing and leaves every core table unchanged (test `test_rerun_changes_nothing`).

---

## 3. Idea 2: five layers and cleaning (slides 18 and 19)

### 3.1 The layers and why each exists

| Layer | Content | Why it exists |
| --- | --- | --- |
| **raw** | 15 tables `raw_<source>_<table>`: untouched copies of the source rows with the source column names, plus the batch identifier and the copy time | Any number in the warehouse can be traced back to the exact source row and the batch that brought it. Cleaning rules can be changed and replayed without re-reading the sources. |
| **stg** | 15 views `stg_<source>_<table>` that standardize identifiers, time, units, codes and text, and mark each row with a `reject_rule` (empty when the row can load); the table `stg_rejected` | Every cleaning rule exists in exactly one place. Rows that cannot be cleaned or matched are set aside with a reason instead of being dropped. |
| **core** | The star schema: dimensions (`dim_creator`, `dim_video`, `dim_category`, `dim_date`, `dim_month`, `dim_creator_pii`), mappings and facts | Everyone uses the same meaning of view, qualified view, creator, tier, segment and category. |
| **mart** | Monthly summaries frozen per snapshot: `mart_creator_category_month`, `mart_creator_month`, `mart_segment_month`, `mart_dq_result` | The models run in milliseconds on a few thousand rows instead of scanning events, and every run of a month uses exactly the same inputs. |
| **results** | Model results (tables prefixed `dss_`): rates, payouts, plans, KPIs and the settlement ledger | Results are stored with their run identifier; inputs are never overwritten. |

### 3.2 Cleaning rules

The stg views apply the rules below; the complete list with every source column is in [dw-schema.md §2.3](../dw-schema.md).

| Problem | Example | Rule |
| --- | --- | --- |
| Creator identifier | `123`, `cr_000123`, `CR000123` | Digits padded to six behind `CR`: `CR000123` |
| Video identifier | `V000123456` | Lower case: `v000123456` |
| Impression without creator | S2 rows | Creator and category from `dim_video` |
| Time | Epoch ms, Vietnam-time datetimes, `INT` days, text dates | UTC instants (`*_at`), Vietnam days (`*_date`), `yyyymm` months |
| Units | Seconds, percent | Milliseconds, ratios in [0, 1] |
| Codes | `Gold`, `ENDED`, `OK`, `SUSPICIOUS`, `BANNED`, `foryou`, `Nữ` | `T1`, `TERMINATED`, `CLEAN`, `FLAGGED`, `SUSPENDED`, `FOR_YOU`, `FEMALE` |
| Category | `101`, `101_v2`, `Tech `, `zz_legacy` | Through `map_category`; an unknown code becomes `GENERAL` and is flagged |
| Free text | `ha noi`, ` HÀ NỘI`, decomposed Unicode | NFC, trimmed, single spaces, lower case, then mapped to a province or country code |
| Sentinel | Birth date `1900-01-01` | Unknown (`NULL`) birth year |
| Duplicates | Same `event_id` twice | Kept twice in raw, counted once in core |
| Personal data | Name, gender, birth date | Moved to the restricted `dim_creator_pii` |

### 3.3 Rows set aside and retried

When a view cannot clean or match a row, the row is recorded in `stg_rejected` with one of four rules: `NO_CREATOR` (the video or creator is not in core yet), `BAD_DATE`, `BAD_CODE` or `BAD_AMOUNT`, together with a readable reason and the complete raw row as JSON. Nothing is dropped silently.

Every later batch retries the unresolved rows: each load step reads the stg rows of the current batch and also the rows whose key is still unresolved in `stg_rejected`. Because the stg views evaluate their rules against the current core tables, a row rejected for an unknown video loads as soon as the video's catalog row has been copied. The reject is then marked resolved by inserting a new version with `resolved = true`; it is never deleted, so the history of data problems remains auditable.

For every batch and source table, the ETL records how many rows were copied (raw), set aside (rejected) and loaded (core) in `etl_batch_count`. When nothing is lost, raw = core + rejected. The Month data page of the user interface shows these three numbers per source, and the quality gate verifies the identity for the month's daily statistics.

### 3.4 Recomputing a month as one piece

When Finance re-sends a month, or a late correction changes many rows of a past month, the affected month is rebuilt in a temporary table and swapped in with a single `ALTER TABLE ... REPLACE PARTITION` (for `fact_creator_category_daily` and `fact_finance_payout_month`; the calendar dimensions are swapped with `EXCHANGE TABLES`). Upserting row by row would leave behind rows whose key changed or disappeared; the swap guarantees that readers never see half old and half new data. In the tests, Finance first sends January with two creators and then re-sends it with one creator removed and the other's amount corrected; after the next batch the fact table contains exactly the re-sent month (`test_finance_month_swapped_as_one_piece`).

### 3.5 Worked example: one play through the layers (slide 19)

Slide 19 follows one play of creator 123 on video V77. The ETL test `test_slide_19_play_standardized` reproduces the raw and stg rows and the core key; the mart and dss rows of the slide are illustrative.

| Layer | Record | What happened |
| --- | --- | --- |
| raw | `raw_va_play_events`: `event_id` `e-019`, `video_id` `v000000077`, `creator_id` `123`, `event_ts` `1771039200000`, `watch_sec` `12` | Copied exactly as S1 sent it. |
| stg | `stg_va_play_events`: `creator_id` `CR000123`, `event_at` `2026-02-14 03:20:00 UTC`, `event_date` 14 February (Vietnam day), `watch_ms` `12000`, `is_qualified` true | Identifier standardized, time converted to UTC, seconds converted to milliseconds; a play of at least 5 s is qualified. |
| stg (reject) | Play `e-404` of the unknown video `v000000404` | Not loaded; recorded in `stg_rejected` with `NO_CREATOR` and retried by later batches. |
| core | `fact_play_event` row with the `creator_key` of CR000123's Tier 2 version valid on 14 February; `fact_creator_category_daily` row for that key, `ENT`, 14 February, 1,200 views | The play fact points to the creator version valid on its day. The daily fact is built from S1's daily statistics of the video (1,200 views on 14 February), joined with the category of the video. |
| mart | `mart_creator_category_month`: CR000123, ENT, February: views and qualified views of the month, net of fraud as known at the cut-off | All days added up and frozen at the cut-off. The models read only this layer. |
| results | `dss_run_category_rpm` and `dss_run_creator_category`: the ENT rate and the creator's merit | On the slide: 22,800 qualified views × 6,500 VND / 1,000 = 148,200 VND, stored with the run. |

One difference from the slide is deliberate: the slide shows the play counted "+1 view" into the daily row. In the implementation, the daily facts are built from the complete daily rollups of S1 (`video_daily_stats`) and S2 (`impression_daily`), while the play and impression events are samples loaded into the event facts. Counting the daily views from a sample would understate them.

---

## 4. Idea 3: star schema (slides 20 and 21)

![Star schema around fact_creator_category_daily](diagrams/star-schema.png)

*Figure 2. The central fact and its three dimensions.*

### 4.1 The star

The central fact is `fact_creator_category_daily`: **one row per creator version, category and day**, with views, qualified views, watch time, impressions, likes, shares, clicks, comments, completion sum and the number of videos with views. It joins three dimensions:

- `dim_creator` on `creator_key` (the creator version, SCD Type 2; see §5),
- `dim_category` on `category_id` (`EDU`, `TECH`, `MUSIC`, `ENT`, `GENERAL`),
- `dim_date` on `date` (with the month, the holiday and Tết flags and the season index).

The other facts follow the same pattern at their own grain: `fact_video_daily` (video × day, the source of the central fact), `fact_play_event` and `fact_impression_event` (events), `fact_fraud_audit_version` (creator × day × audit revision), `fact_finance_payout_month` (creator × month), `fact_fund_budget_month` (month) and `fact_capacity_forecast_month` (month × surface). The same traffic is therefore held at three grains: event, day, and the monthly mart that the models read.

### 4.2 Why a star schema

- **Simple questions are simple queries.** "Views by tier by month" is a join of the fact to `dim_creator` and `dim_date` and a sum.
- **One place for descriptions.** A tier change adds one dimension row; it does not rewrite millions of facts.
- **New analyses need no schema change.** The six extra analyses X1 to X6 of [dw-schema.md §5.3](../dw-schema.md) (recommender experiment, traffic concentration, an alternative engagement bonus, viewing quality by device, payout by province, data freshness) run on the existing tables.

### 4.3 Worked example: views by tier (slide 21)

The ETL test `test_slide_21_views_by_tier_on_the_day` loads two Entertainment videos. Video `v000000077` belongs to CR000123, who is promoted from Tier 2 to Tier 1 on 15 February; video `v000000205` belongs to CR000205, a Tier 1 creator throughout.

| Fact row: `creator_key` | `date` | `views` | Version in `dim_creator` |
| --- | --- | ---: | --- |
| CR000123, version valid on 14 February | 2026-02-14 | 1,200 | T2 |
| CR000123, version valid on 16 February | 2026-02-16 | 1,500 | T1 |
| CR000205 | 2026-02-14 | 800 | T1 |
| CR000205 | 2026-02-16 | 700 | T1 |

```sql
SELECT tier, sum(views)
FROM fact_creator_category_daily JOIN dim_creator USING (creator_key)
WHERE category_id = 'ENT' AND date BETWEEN '2026-02-01' AND '2026-02-28'
GROUP BY tier
```

returns T1 3,000 and T2 1,200. One join and one sum suffice, and because each fact row points to a creator version, the same creator's views of 14 February count as Tier 2 and those of 16 February as Tier 1.

### 4.4 Resolving the version at load time

The `creator_key` of every fact is resolved when the fact is loaded, with an `ASOF` join that picks the creator version with the greatest `valid_from` on or before the fact's day:

```sql
ASOF LEFT JOIN (SELECT creator_id, valid_from, creator_key FROM dim_creator FINAL) AS k
    ON k.creator_id = s.creator_id AND s.date >= k.valid_from
```

Plays carry their creator; impressions and daily statistics take the creator from the video; audits take it from the creator reference; Finance payouts use the version valid on the last day of the month. Dimensions are loaded before facts in every batch, so the version a fact needs exists when the fact arrives.

---

## 5. Idea 4: creator history, SCD Type 2 (slide 22)

![SCD Type 2 timeline of one creator](diagrams/scd2-timeline.png)

*Figure 3. The versions of CR000123 and the facts that point to each.*

### 5.1 The problem

The CRM keeps one row per creator and contract and overwrites it when the tier, the contract status or the location changes. The previous value is lost. The DSS, however, must know a creator's tier **at the start of the month** (protection on the payout floor depends on it) and the tier **on each day** (to report views by tier correctly).

### 5.2 The solution

`dim_creator` is a slowly changing dimension of Type 2: when a tracked attribute changes, the current row is closed and a new row with a new surrogate key `creator_key` and validity dates is added. The tracked attributes are the tier, the contract identifier, type and status, the province and country codes, the payout method, the deletion flag and the primary category. The validity interval is `[valid_from, valid_to)`; the open version has `valid_to = 2100-01-01` and `is_current = true`.

Each version also stores the creator's **segment**: `NEW` during the first 90 days after joining, then the tier. Because the segment changes on day 90 without any CRM change, the ETL inserts a **graduation version** on that day. The segment of any creator on any day is therefore a lookup, and both the plan baseline (segment at month start) and the plan-versus-actual review use the same definition.

The change day is the Vietnam day of the later `updated_at` of the creator row and its latest contract. A change dated after the current version's start opens a new version; a change dated on or before it corrects the current version in place (same key, higher `_version`). The detailed algorithm is in [dw-schema.md §3.3](../dw-schema.md).

### 5.3 Worked example (slide 22)

CR000123 joined on 1 November 2025 with a Silver contract. On 15 February 2026 the CRM overwrites the contract tier with Gold; the CRM itself keeps only the Gold row, updated 15 February. After the batches of 3 February and 3 March 2026, the warehouse holds (test `test_slide_22_creator_versions`):

| Version | `tier` | `segment` | `valid_from` | `valid_to` | Origin |
| --- | --- | --- | --- | --- | --- |
| 1 | T2 | NEW | 2025-11-01 | 2026-01-30 | First load; the creator joined on 1 November |
| 2 | T2 | T2 | 2026-01-30 | 2026-02-15 | Graduation on day 90 |
| 3 | T1 | T1 | 2026-02-15 | open | CRM change on 15 February |

Facts of 1 to 14 February point to version 2 and facts of 15 to 28 February to version 3. The February payout uses the version valid on 1 February: Tier 2. The creator therefore **is not protected in February** even though the CRM already shows Gold, and the warehouse test `test_slide_22_february_tier_at_start_and_not_protected` confirms that another creator promoted on 15 February, with eight videos and a payout in January, is eligible but not protected in the February inputs.

Slide 22 shows only versions 2 and 3; version 1 exists because the implementation stores the segment on each version.

---

## 6. Idea 5: as known at payout (slide 23)

![Audit timeline: views held at one payout and paid at the next](diagrams/audit-timeline.png)

*Figure 4. Audits arrive after the traffic they judge; the payout uses only what was known at its cut-off τ.*

### 6.1 The problem

Trust & Safety audits every creator-day for invalid traffic, but the audit completes one to four days after the day it judges, sometimes up to thirteen days later, and about 1% of audits are revised fifteen days after the first verdict. The payout of month `m` cannot wait for every audit, yet it must not pay views that may turn out to be fraudulent, and it must remain reproducible: recomputing a past payout must give the same result even though more audits have arrived since.

### 6.2 The solution

1. **Every audit revision is kept** in `fact_fraud_audit_version` with the instant it was recorded (`recorded_at`). The status of a creator-day **as known at τ** is the revision with the latest `(recorded_at, revision)` among those recorded at or before τ.
2. **Each snapshot fixes τ** (`input_snapshot.audit_as_of`, by default the ETL cut-off of the month) and computes the month's inputs with the audits as known at τ (queries Q1 and Q2):
   - a day audited `CLEAN` or `FLAGGED` pays its net views, qualified views × (1 − invalid traffic ratio); the removed part is reported as invalid;
   - a day **without any audit by τ is held**: its views are not paid this month;
   - a `SUSPENDED` day (`BANNED` in S3) is blocked, and a creator with any suspended day is not eligible for the month;
   - the identity gross = net + invalid + held + blocked holds for every row (verified by the gate).
3. **The settlement ledger** `dss_settlement_ledger` records, when a payout run is approved, what was settled for every creator × category × day: `PAID` days (views settled and the rate per 1,000 views including the engagement bonus), `HELD` days (nothing settled; the gross views are recorded), `RELEASED` days (earlier held days whose audit is now known) and `ADJUSTED` days (earlier paid days whose audit changed). It stores the gross qualified views at the time of payment, so later corrections of view counts cannot change past settlements.
4. **Held views are released** in a later month: Q1 finds days whose latest ledger entry is `HELD` and whose audit is now `CLEAN` or `FLAGGED`, and adds their net views to the month's payable views (`released_qviews`).
5. **Audit adjustments** settle days already paid whose audit changed after payment. For each such day, a_i = (gross at payment × (1 − current ratio), or 0 if now suspended, − views already settled) / 1,000 × the rate of the first payment. Q2 computes a_i per creator as known at τ and **freezes it in the snapshot** (`mart_creator_month.audit_adjustment_vnd`), so a rerun of an old run uses exactly the same value. Following the slides literally (decision D4), a_i is part of each creator's pay inside the budget: pay_i = merit + top-up + a_i, Σ pay_i = B, and the floor applies to pay_i including a_i.
6. **Carry-over.** When a claw-back exceeds a creator's pay, the payable amount is zero and the negative remainder is carried to the next month (`carry_out_vnd` of the run becomes `carry_in_vnd` of the next snapshot).

### 6.3 Worked example: held, then paid (slide 23)

From the warehouse fixture (`test_slide_23_views_held_at_september_payout_then_released`): creator CR000001 has 900 qualified Education views on 30 August 2026. The audit of that day is recorded only on 10 September.

| Date | Event | Effect |
| --- | --- | --- |
| 30 August | 900 qualified views | Loaded into the daily facts |
| 3 September (τ of the August payout) | No audit for 30 August yet | `held_qviews` = 900 in the August mart; the ledger records 30 August as `HELD` when the August run is approved |
| 10 September | Audit recorded: `OK`, 0% invalid | Stored as a new audit version |
| 1 October (τ of the September payout) | The audit is known | `released_qviews` = 900 in the September mart; the 900 views are paid with September's rates; the ledger records `RELEASED` |

Because every audit keeps its recording time, the August payout can still be recomputed with the audits as known on 3 September, and it will hold the 900 views again.

### 6.4 Worked example: the −5,808 VND adjustment

From the same fixture (`test_audit_adjustment_of_worked_example`): CR000001 has 2,000 qualified Education views on 29 August. The first audit, recorded on 31 August, says `OK` with 0% invalid traffic, so the August payout pays all 2,000 views at 14,520 VND per 1,000 views (an Education rate of 12,100 VND times an engagement bonus of 1.2). On 20 September a revised audit (revision 2) marks the day `SUSPICIOUS` with 20% invalid traffic. At the September cut-off the adjustment is:

(2,000 × (1 − 0.20) − 2,000) / 1,000 × 14,520 = −400 / 1,000 × 14,520 = **−5,808 VND**.

On 5 October the source later corrects the view count of 29 August (to 5,000 qualified views). The adjustment stays −5,808 VND (`test_audit_adjustment_ignores_late_view_corrections`), because the ledger recorded the 2,000 views as they were at payment. The September snapshot stores −5,808 in `mart_creator_month.audit_adjustment_vnd`, and the solver input (Q3) returns the same value (`test_snapshot_freezes_the_audit_adjustment`).

The same fixture also produces the net views of the worked example: on 1 September CR000001 has 10,000 qualified Entertainment views audited `SUSPICIOUS` at 50% and on 2 September 2,000,000 audited `OK` at 1%, so the September mart holds 5,000 + 1,980,000 = 1,985,000 net Entertainment views (`test_worked_example_net_views`).

---

## 7. Idea 6: two stores (slide 24)

| | Warehouse | Application database |
| --- | --- | --- |
| Engine | ClickHouse 24.8 (column store) | PostgreSQL 16 (relational) |
| Holds | Raw copies, staging, dimensions, facts, marts, per-creator results, settlement ledger, KPIs (43 tables, 18 views) | Users, snapshots, policies, gate limits, payout runs, exposure plans, decision log, month summaries (8 tables) |
| Workload | Monthly scans and aggregations over event-scale data; append-only loads | Few rows whose status changes; concurrent approvals |
| Why it fits | Monthly partitions, sort keys on creator and date, compressed columns, fast aggregation | Transactions, foreign keys, check constraints, and the partial unique index "one approved payout run per month", enforced even when two people approve at the same instant |
| Trade-off | No efficient in-place update and no multi-row transactions: a changed row is inserted again with a higher `_version` and readers take the latest one; a recomputed month is swapped in as a partition | Not suited to scanning hundreds of millions of rows |

The two stores are linked by identifiers only: the application passes the identifiers of the snapshot, the approved runs and plans, and the policy values to the warehouse queries as parameters, and the warehouse stores results under the run and plan identifiers that the application created.

---

## 8. Idea 7: the quality gate (slide 25)

### 8.1 Procedure

1. During the ETL, rows that cannot be cleaned or matched go to `stg_rejected` with a reason.
2. When the Analyst freezes a month (creates a snapshot), the gate runs query Q9, which evaluates six checks and stores them in `mart_dq_result` with the measured value, the threshold and the status `PASS`, `WARN` or `FAIL`. A check passes when its value is at most the threshold; otherwise it takes its severity.
3. The snapshot records `dq_passed` (true when no check is `FAIL`) and a copy of the six results.
4. A payout run whose snapshot did not pass cannot be approved: the approval is refused with HTTP 409, "The snapshot failed the data-quality gate". Runs can still be calculated for review.

### 8.2 The six checks

| # | Check | Identifier | Measured value | Threshold | Severity |
| --- | --- | --- | --- | --- | --- |
| 1 | Events without a known creator | `DQ_NO_CREATOR` | Number of unresolved `NO_CREATOR` rows in `stg_rejected` (all sources) | 0 | WARN |
| 2 | View counts consistent between layers | `DQ_LAYERS` | Number of failed identities among three: (a) the month's distinct raw daily-stat rows = the month's rows in `fact_video_daily` + the unresolved rejected daily-stat rows; (b) the month's views in `fact_video_daily` = the month's views in `fact_creator_category_daily`; (c) every row of the snapshot's `mart_creator_category_month` satisfies gross = net + invalid + held + blocked (to within one view) | 0 | FAIL |
| 3 | Unmapped categories | `DQ_UNMAPPED` | Share of the month's views on videos whose category code was unknown and fell back to `GENERAL` | Business limit, default 0.02 | FAIL |
| 4 | Reasonable budget | `DQ_BUDGET` | Number of failed conditions among three: the month has a Finance budget; its reserve is between 0 and the reserve limit (default 10%); its fund is within the change limit of last month's fund (default 30%, when last month has a budget) | 0 | FAIL |
| 5 | Pending-audit share | `DQ_PENDING` | Held qualified views / gross qualified views in the snapshot | Business limit, default 0.10 | WARN |
| 6 | Duplicate run identifiers | `DQ_RUN_DUPLICATE` | Number of (run, creator) pairs that appear more than once in `dss_run_creator_payout` | 0 | FAIL |

**Technical and business limits.** Checks 1, 2 and 6 test the correctness of the loading and of the results, so their limits are fixed at 0. Checks 3, 4 and 5 encode what the business accepts (how many uncategorized views, how large a reserve or a change of the fund, how many views may wait for audits), so their limits are business settings: they live in the versioned table `dq_rule_set` of the application database, the approver or Finance saves a new version on the Month data page (`POST /api/dq-rules`), and each snapshot records the version it used (`input_snapshot.dq_rule_version`). A new version applies the next time a month is frozen. The Month data page lists the checks in this order with their measured values and limits; for check 4 it shows the measured reserve and fund change against the limits of the version used, and for each check whether a failure blocks approval.

The warnings are informative: a pending-audit share above its limit means that an unusual amount of the month's views will be paid only next month, and unresolved `NO_CREATOR` rows usually belong to videos whose catalog row arrives after the cut-off (the simulator writes three such videos on the last day of every month), which load in the next batch.

### 8.3 Evidence from the tests and the demonstration

- The warehouse fixture produces `DQ_NO_CREATOR` = WARN (a play of an unknown video) and `PASS` for the five other checks, and exactly six rows per snapshot (`test_data_quality_checks`, `test_gate_writes_exactly_six_checks`).
- A fund that changes by more than 30% from one month to the next makes `DQ_BUDGET` fail (`test_budget_check_fails_when_fund_changes_over_30_percent`).
- In the demonstration data (2,000 creators, January to May 2026) every month passes the gate; the pending-audit share is about 2% and the invalid-traffic share about 2.6% of gross qualified views.

---

## 9. From data to decision: the governance chain

The data management subsystem ends where the model management subsystem begins, and the hand-over is itself governed:

1. **Snapshot.** The Analyst freezes the month: Q1 and Q2 build the marts as known at τ, Q9 runs the gate, and `input_snapshot` records the identifier, τ and the gate result.
2. **Policy.** The parameters (fund, reserve, floor, ψ, s_new and the payout rules) are an immutable policy version in the application database.
3. **Run.** Each payout calculation reads only the snapshot's marts and one policy version, and writes its results under a new run identifier.
4. **Approval.** The Approver approves one run per month; the database refuses a second one. The approval writes the settlement ledger.
5. **Payment.** Finance pays the approved run: the payslips are written to the Finance source database, and the next ETL batch brings them back into `fact_finance_payout_month`, where they become next month's "last month's pay" and therefore next month's floors.

Because the snapshot, the policy version and the code determine the result, any run can be recomputed and compared with the stored result (rerun). In the demonstration, rerunning a May payout run reproduces all 2,530 creators with a difference of 0 VND.
