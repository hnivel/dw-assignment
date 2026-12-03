# Data Warehouse Schema: Creator Resource Allocation DSS

**Version:** 1.4 (changelog at the end)

The runnable DDL is in [dw-schema-ddl.sql](dw-schema-ddl.sql) (warehouse: 43 tables and 18 views) and [dss-app-schema.sql](dss-app-schema.sql) (application database: 8 tables). The DDL of the six simulated source databases is in [sources/](sources/), one file per database. The ETL that moves data between the layers is written in SQL in [be/app/etl_sql/](be/app/etl_sql/) and orchestrated by [be/app/etl.py](be/app/etl.py). This document explains the design; the companion documents [docs/data-management.md](docs/data-management.md) and [docs/architecture.md](docs/architecture.md) place it in the context of the whole system.

---

## TL;DR

- **Six source databases, six designs.** Three PostgreSQL databases (S1 Video Analytics, S3 Trust & Safety, S6 Reference) and three MySQL databases (S2 Content Distribution, S4 Creator CRM, S5 Finance). Each keeps the conventions of the team that owns it: different identifiers, time zones, units, codes and update behaviour (§1, Appendix A).
- **Acquisition as of a cut-off.** Every ETL batch runs "as of" a timestamp and copies only source rows stamped at or before it. Large tables are read incrementally over a 60-day look-back window with an anti-join against the rows already copied; small tables are read in full and the copy is skipped when nothing changed (§1.3).
- **Five layers:** `raw_*` (untouched copies) → `stg_*` (views that clean and standardize; rows that cannot load go to `stg_rejected` with a reason and are retried) → core star schema (`dim_*`, `fact_*`) → `mart_*` (frozen monthly model inputs) → `dss_*` (model results). Nothing is dropped silently (§2).
- **Star schema with surrogate keys.** `dim_creator` is a Type 2 slowly changing dimension: every change of tier, contract or location, and the graduation of a NEW creator after 90 days, opens a new version with its own `creator_key`. Every fact that concerns a creator stores the `creator_key` of the version valid on the fact's day, resolved by an `ASOF` join (§3).
- **One identifier per thing:** creator `CR000123`, video `v000123456`, category `EDU`/`TECH`/`MUSIC`/`ENT`/`GENERAL`, everywhere after staging.
- **No updates in place.** A changed row is inserted again with a higher `_version`; readers take the latest version (`FINAL` or `argMax`). A recomputed month is rebuilt in a temporary table and swapped in as one partition (`REPLACE PARTITION`), so readers never see half old and half new data.
- **Two stores.** ClickHouse holds the warehouse (large scans, append-only); PostgreSQL holds the application records (policies, snapshots, runs, plans, approvals), which need transactions and unique constraints (§6).

---

## 1. Sources

### 1.1 The six source databases

Each team owns one database. The simulator ([docs/simulation.md](docs/simulation.md)) writes into them month by month with the timestamps the real systems would give the rows; the ETL only reads them.

| # | Source | Engine and database | Tables | Design particularities |
| --- | --- | --- | --- | --- |
| S1 | Video Analytics | PostgreSQL `video_analytics` | `video_catalog`, `play_events`, `video_daily_stats` | Time as `BIGINT` epoch milliseconds (UTC); durations and watch time in **seconds**; completion in **percent** (0 to 100); `play_events` has no unique key, so duplicated events occur; the creator is identified by the CRM's internal number (`123`); legacy category codes (`101` and `101_v2` mean Education, `Tech ` with a trailing space, unknown codes such as `zz_legacy`); the catalog row of a video can be written after the video's first statistics |
| S2 | Content Distribution | MySQL `content_distribution` | `impression` (sample of the event log), `impression_daily`, `capacity_forecast` | camelCase column names; `DATETIME` values in Vietnam time without a zone; recommender model and experiment stored in `JSON` columns; video identifier in upper case (`V000123456`); **no creator identifier anywhere**; month as text `2026-06` |
| S3 | Trust & Safety | PostgreSQL `trust_safety` | `"AuditResults"` | PascalCase quoted identifiers; `TIMESTAMP` without zone in Vietnam time; traffic day as `INT` `20260901`; verdicts `OK`, `SUSPICIOUS`, `BANNED`; invalid traffic in **percent**; creator reference `cr_000123`; a corrected audit is a **new row** with a higher `Revision`, the earlier revision is kept |
| S4 | Creator CRM | MySQL `creator_crm` | `creator`, `contract` | Rows are **overwritten in place**, so the source keeps no history; tier names `Gold`, `Silver`, `Bronze`; contract status `ENDED`; free-text province and country in several spellings and two Unicode normal forms; gender `M`, `Nam`, `F`, `Nữ`; birth date `1900-01-01` means unknown; personal data mixed with business attributes |
| S5 | Finance | MySQL `finance` (legacy) | `creator_payout`, `fund_budget` | Period and dates stored as `VARCHAR` (`2026-09`, `dd/MM/yyyy`); amounts as `DECIMAL(18,0)`; reserve `4` meaning 4%; a correction **overwrites the whole month** (rows can disappear) |
| S6 | Reference | PostgreSQL `reference` | `category_mapping`, `holiday_calendar`, `province_mapping`, `country_mapping` | Maintained by hand: leading and trailing spaces, mixed case, decomposed Unicode (NFD), lower-case codes; no timestamp column |

Every column of every source table is listed in Appendix A.

### 1.2 How the warehouse reaches the sources

ClickHouse reads the sources directly through its PostgreSQL and MySQL database engines. At the start of every batch, `attach_sources` (in [be/app/sources.py](be/app/sources.py)) recreates one ClickHouse database per source, named `src_<database>` (for example `src_video_analytics`, `src_creator_crm`), from the connection settings in the environment (host, port, user; the password, if any, comes from an environment variable). The ClickHouse names are fixed, so the ETL SQL can refer to `src_creator_crm.creator` whatever the physical database is called; the tests use the same SQL against prefixed copies of the sources (`check_creator_crm` and similar). MySQL `DATE` columns are read as `Date32`, because the CRM writes unknown birth dates as `1900-01-01`, which lies before the range of the ClickHouse `Date` type.

### 1.3 Acquisition rules

An ETL batch is called with a cut-off time `as_of` (UTC). For a month `m` the application uses noon UTC three days after the end of the month (`months.default_tau`), for example `2026-03-03 12:00 UTC` for February 2026. The batch identifier is `ETL-<as_of as yyyymmddHHMM>-<n>`, where `n` counts the batches already run with the same cut-off, so a rerun with the same `as_of` gets a new identifier.

Three rules govern what a batch copies into `raw`:

1. **As-of filter.** Only source rows whose timestamp is at or before `as_of` are copied. The simulator writes some rows in advance with a future timestamp (an audit completed on 10 September is written when August is simulated), so the filter is what makes the warehouse see exactly what the source systems had at the cut-off. Reference tables have no timestamp and are always read as they are.
2. **Incremental read of large tables.** Event tables, daily statistics and audits are read over a **60-day look-back window** ending at `as_of` (`LOOKBACK` in `etl.py`), and an **anti-join** on the natural key plus the source timestamp excludes rows already present in `raw` within the same window. A row written late for a past day (an audit revision, a corrected daily statistic) therefore still arrives in the next batch, and a row already copied is never copied twice. The video catalog has no look-back limit, because a fact of a video whose catalog row was never copied could never load.
3. **Full read of small tables, skipped when unchanged.** CRM, Finance, capacity forecasts and reference tables are read in full (still subject to the as-of filter where they have a timestamp). Before inserting, the batch compares the row count and the sum of `cityHash64` over every row of the source with the same figures for the latest copy in `raw`; when both are equal the copy is skipped, so an unchanged table does not grow `raw` with every batch.

| Source table | Read | Time column used for the as-of filter and the window | Anti-join key |
| --- | --- | --- | --- |
| S1 `video_catalog` | Incremental, no look-back limit | `updated_ts` (epoch ms) | `(video_id, updated_ts)` |
| S1 `play_events` | Incremental, 60 days | `event_ts` (epoch ms) | `(event_id, event_ts)` |
| S1 `video_daily_stats` | Incremental, 60 days | `updated_at` | `(video_id, stat_date, updated_at)` |
| S2 `impression` | Incremental, 60 days | `servedAt` (Vietnam time) | `(impressionId, servedAt)` |
| S2 `impression_daily` | Incremental, 60 days | `updatedAt` (Vietnam time) | `(statDate, videoId, updatedAt)` |
| S3 `AuditResults` | Incremental, 60 days | `AuditedAtLocal` (Vietnam time) | `(CaseId, Revision, AuditedAtLocal)` |
| S2 `capacity_forecast` | Full, skipped when unchanged | `createdAt` | none |
| S4 `creator`, `contract` | Full, skipped when unchanged | `updated_at` | none |
| S5 `creator_payout`, `fund_budget` | Full, skipped when unchanged | `updated_at` | none |
| S6 all four tables | Full, skipped when unchanged | none | none |

Because every rule is driven by `as_of`, running the same batch twice changes nothing: the second run copies no row and the core tables keep the same counts (test `test_rerun_changes_nothing` in `be/tests/test_etl.py`).

---

## 2. Layers and cleaning

![ETL flow from the six sources through raw, stg and core to the marts](docs/diagrams/etl-flow.png)

*Figure 1. One ETL batch: sources read as of the cut-off, copied to raw, standardized by the stg views, loaded into the star schema; rejected rows wait in stg_rejected.*

### 2.1 The five layers

| Layer | Objects | Engine | Written by | Purpose |
| --- | --- | --- | --- | --- |
| `raw` | `raw_<source>_<table>`, 15 tables (`raw_va_*`, `raw_cd_*`, `raw_ts_*`, `raw_crm_*`, `raw_fin_*`, `raw_ref_*`) | `MergeTree`, append-only | `extract.sql` | Untouched copy of each source table with the source column names and types, plus `_batch_id` and `_ingested_at`. Any number in the warehouse can be traced back to the exact source row and the batch that copied it. |
| `stg` | 15 views `stg_<source>_<table>`, three helper views (`stg_crm_creator_state`, `stg_crm_creator_change`, `stg_row_status`), and the table `stg_rejected` | Views; `stg_rejected` is a `ReplacingMergeTree` | Views are computed on read; `rejects.sql` writes `stg_rejected` | Every cleaning rule lives in one place. Each view returns the standardized row, the source key (`row_key`), the raw row as JSON (`raw_row`) and a `reject_rule` that is empty when the row can load. |
| core | 8 dimension and mapping tables, 8 fact tables | `ReplacingMergeTree` (and `MergeTree` for audits) | `reference.sql`, `creator_scd2.sql`, `creator_graduation.sql`, `video.sql`, `facts.sql`, `creator_category_month.sql`, `finance_month.sql`, `finance.sql` | One consistent model shared by every query: the same meaning of view, qualified view, creator, tier, segment and category. |
| `mart` | `mart_creator_category_month`, `mart_creator_month`, `mart_segment_month`, `mart_dq_result` | `ReplacingMergeTree` / `MergeTree` | Queries Q1, Q2, Q9, Q12 (§5) | Small monthly summaries frozen per snapshot. The models read only marts, never events. |
| results | `dss_run_*`, `dss_exposure_plan_segment`, `dss_settlement_ledger`, `dss_kpi_result` | `MergeTree` | The application (payout runs, plans, approval) | Model results. Every run writes under a new identifier; inputs and results are never overwritten. |

The ETL also writes the bookkeeping table `etl_batch_count` (rows per source table and per layer, one set per batch).

### 2.2 Order of one batch

`etl.run(as_of)` executes the SQL files of `be/app/etl_sql/` in this order:

1. `extract.sql`: copy the sources into `raw` (§1.3).
2. `reference.sql`: load `map_category` from the latest reference copy, rebuild `dim_date` (every day of 2024 to 2027 with its holiday, Tết flag and season index) and `dim_month`, and swap both in with `EXCHANGE TABLES`.
3. `creator_graduation.sql`, `creator_scd2.sql`, `creator_graduation.sql` again: maintain the creator history (§3.3). Dimensions load before facts, so every fact finds the version it belongs to.
4. `video.sql`: load `dim_video` and record every creator identifier seen in `map_creator_identity`.
5. `facts.sql`: load `fact_video_daily`, `fact_play_event`, `fact_impression_event` and `fact_fraud_audit_version` from the stg rows of this batch and from the rejected rows being retried.
6. `creator_category_month.sql`, once per month touched by the batch: rebuild that month of `fact_creator_category_daily` and swap it in (§2.5).
7. `finance_month.sql`, once per month present in the latest Finance copy and touched by the batch: rebuild that month of `fact_finance_payout_month` and swap it in.
8. `finance.sql`: load `fact_fund_budget_month` and `fact_capacity_forecast_month`.
9. `rejects.sql`: resolve earlier rejects whose row loads now, and set aside the rows of this batch that cannot load.
10. `counts.sql`: write the raw, rejected and core row counts of the batch to `etl_batch_count`.

### 2.3 Cleaning rules

All rules are implemented in the `stg_*` views at the end of `dw-schema-ddl.sql`.

| Problem | Example in the sources | Rule |
| --- | --- | --- |
| Creator identifier | `123` (S1, S4), `cr_000123` (S3), `CR000123` (S4, S5) | Extract the digits and write `CR` followed by the digits padded to six (`CR000123`). Every identifier seen is stored in `map_creator_identity` with its source system and whether it matched a known creator. |
| Video identifier | `v000123456` (S1), `V000123456` (S2) | Trim and lower-case. |
| Impression without creator | S2 has no creator column | The creator and the category are taken from `dim_video` through the video identifier. |
| Video or creator not known yet | A play or daily statistic of a video whose catalog row has not arrived; an audit of a creator not yet in the CRM copy | The row does not load into core. It goes to `stg_rejected` with `NO_CREATOR` and is retried by every later batch. |
| Time | Epoch milliseconds (S1), Vietnam-time `DATETIME`/`TIMESTAMP` (S2, S3, S4, S5), `INT` `20260901` (S3), text `dd/MM/yyyy` (S5), text `2026-09` (S2, S5) | Instants are stored in UTC in `*_at` columns; days are Vietnam days in `*_date` columns; months are `UInt32` `yyyymm`. An unparsable date sends the row to `stg_rejected` with `BAD_DATE`. |
| Units | Seconds, percent | Durations and watch time in milliseconds; completion, invalid traffic and reserve as ratios between 0 and 1. Completion is stored as `completion_sum` = ratio × views, so averages are always view-weighted and never averages of averages. |
| Codes | `Gold`/`Silver`/`Bronze`, `ENDED`, `OK`/`SUSPICIOUS`/`BANNED`, `foryou`, `M`/`Nam`/`F`/`Nữ`, `ewallet` | `T1`/`T2`/`T3`, `TERMINATED`, `CLEAN`/`FLAGGED`/`SUSPENDED`, `FOR_YOU`, `MALE`/`FEMALE`/`UNKNOWN`, `EWALLET`. An unknown tier or verdict sends the row to `stg_rejected` with `BAD_CODE`. |
| Category | `101`, `101_v2`, `Tech `, `ENT `, `Education` | Normalized (NFC, trimmed, lower case) and looked up in `map_category` per source system; an unknown code is mapped to `GENERAL` and flagged (`dim_video.is_category_fallback`), which feeds check `DQ_UNMAPPED`. |
| Sentinel values | Birth date `1900-01-01` | Stored as an unknown birth year (`NULL`). |
| Free text | `ha noi`, ` HÀ NỘI`, `tp   hcm`, decomposed Unicode | NFC normalization, trimming, collapsing of spaces and lower-casing into a match key, then lookup in the province and country mappings. |
| Amounts as text | `DECIMAL` read as text from the legacy Finance database | Parsed to `Decimal(18,0)`; an unparsable gross or net amount sends the row to `stg_rejected` with `BAD_AMOUNT`. |
| Duplicate events | The same `event_id` twice in `play_events` | Both copies are kept in `raw`; the fact table is a `ReplacingMergeTree` keyed on the event, so readers with `FINAL` count it once. |
| Row history | CRM and Finance overwrite rows | The warehouse compares every CRM copy with the current creator version and opens a new version when a tracked attribute changed (§3.3). A Finance month is rebuilt from the latest copy (§2.5). |
| Audit corrections | `Revision` 1, then 2 fifteen days later | Every revision is kept in `fact_fraud_audit_version` with the time it was recorded, so any past payout can be recomputed with the audits as known at its cut-off. |
| Personal data | Name, gender and birth date in the CRM creator row | Separated into `dim_creator_pii` (restricted access); `dim_creator` holds no personal data. |

### 2.4 Rejected rows and retries

A row that a `stg_*` view marks with a non-empty `reject_rule` is not loaded into core. `rejects.sql` records it in `stg_rejected` with the source table, the source key, the rule, a readable reason and the raw row as JSON:

| Rule | Reason stored | Raised by |
| --- | --- | --- |
| `NO_CREATOR` | video or creator not in core yet; retried on the next run | Catalog rows of an unknown creator; plays, daily statistics, impressions and daily impressions of an unknown video; audits and payouts of an unknown creator; contracts without a creator |
| `BAD_DATE` | date or time missing or not parsable | Catalog rows without upload time, events without time, audits without traffic day or record time, CRM creators without join time, Finance rows with an invalid period or payment date, forecasts with an invalid month |
| `BAD_CODE` | code not in the reference list | Unknown tier name, unknown audit verdict, a category mapping to a category that does not exist, a province or country mapping without a code |
| `BAD_AMOUNT` | amount missing or not parsable | Finance payouts without gross or net amount, fund budgets without amount or reserve |

**Retry.** Every load step reads, besides the stg rows of the current batch, the stg rows whose key is still unresolved in `stg_rejected`. Because the stg views evaluate their rule against the current state of core, a play rejected because its video was unknown loads as soon as a later batch has copied the catalog row. After the loads, `rejects.sql` writes a new version of each such reject with `resolved = true`; the reject is never deleted, so the history of every data problem remains visible. Example from the tests: impression `imp-099` of video `V000000099` is rejected with `NO_CREATOR` in the February batch, loads in the March batch once the catalog row has arrived, and its reject is then marked resolved (`test_rejected_impression_retried_when_video_arrives`).

**Reconciliation.** `counts.sql` stores, for every source table and batch, the rows copied to `raw`, the rows set aside and the rows that loaded into core. When nothing is lost, raw = core + rejected; the data-quality check `DQ_LAYERS` (Q9) verifies this identity for the daily statistics of the month, together with two other layer identities.

### 2.5 Recomputing a month as one piece

Some corrections change many rows of a past month at once: Finance re-sends a month (and may remove creators from it), a late daily statistic changes a creator's day, a category is remapped. Upserting row by row would leave behind the rows whose key changed or disappeared. The warehouse therefore rebuilds the whole month and swaps it in atomically:

- `fact_creator_category_daily`: for every month that has a `fact_video_daily` row in the batch, the month is recomputed from `fact_video_daily FINAL` into `tmp_fact_creator_category_daily`, then `ALTER TABLE fact_creator_category_daily REPLACE PARTITION <month> FROM tmp_fact_creator_category_daily`.
- `fact_finance_payout_month`: for every month present in the latest Finance copy and touched by the batch, the month is rebuilt from that copy and swapped in the same way. Example from the tests: Finance first sends January with CR000123 and CR000205, then re-sends January without CR000205 and with a corrected amount for CR000123; after the next batch the fact holds only CR000123 with net 1,350,000 VND (`test_finance_month_swapped_as_one_piece`).
- `dim_date` and `dim_month`: rebuilt in full from the latest holiday calendar into temporary tables and swapped with `EXCHANGE TABLES`.

Readers never observe a month that is half old and half new, because the partition replacement and the table exchange are single operations.

### 2.6 Versions instead of updates

ClickHouse does not update rows in place efficiently and has no multi-row transactions. Every table that can receive a corrected row is a `ReplacingMergeTree(_version)`: the corrected row is inserted again with a higher `_version`, and readers take the latest one with `FINAL` or `argMax`. `_version` is the source update time in milliseconds where one exists (`fact_video_daily`, `dim_video`, `fact_finance_payout_month`), otherwise the load time; `dim_creator` uses a small counter that increases with each correction of a version.

---

## 3. Core: star schema

![Star schema around fact_creator_category_daily](docs/diagrams/star-schema.png)

*Figure 2. The star around the central fact `fact_creator_category_daily` (one row per creator version, category and day) with `dim_creator`, `dim_category` and `dim_date`.*

### 3.1 Grains

The same traffic is held at three grains:

1. **Event:** one play (`fact_play_event`) or one impression (`fact_impression_event`). The simulated sources hold samples of the event logs only (about 10% of creators, one to five events per creator-day); full volume would be hundreds of millions of rows per month.
2. **Day:** one video × day (`fact_video_daily`, from S1 daily statistics joined with S2 daily impressions) and one creator version × category × day (`fact_creator_category_daily`, the sum of the former). The daily facts are complete; they are built from the source rollups, not from the event samples.
3. **Month:** the marts (§4), frozen per snapshot for the models.

### 3.2 Dimensions and mappings

| Table | One row per | Key | Main columns |
| --- | --- | --- | --- |
| `dim_creator` | creator **version** (SCD Type 2) | `creator_key` (surrogate) | `creator_id`, `tier`, `segment`, `valid_from`, `valid_to` (exclusive), `is_current`, contract (`contract_id`, `contract_type`, `contract_status`, dates), `primary_category_id`, `joined_at`, `joined_date`, `province_code`, `province_name`, `country_code`, `partner_manager`, `payout_method`, `is_deleted`, `source_changed_at` |
| `dim_creator_pii` | creator | `creator_id` | `display_name`, `gender`, `birth_year` (restricted access) |
| `dim_video` | video | `video_id` | `creator_id`, `raw_category_code`, `category_id`, `is_category_fallback`, `duration_ms`, `language_code`, `published_at`, `published_date`, `video_status`, `is_monetizable`, `removed_at` |
| `dim_category` | category | `category_id` | `name`, `is_strategic` (EDU), `is_fallback` (GENERAL), `display_order`; five fixed rows inserted by the DDL |
| `dim_date` | day of 2024 to 2027 | `date` | `date_key` (`yyyymmdd`), weekday, `month` (`yyyymm`), `month_start`, quarter, year, `is_weekend`, `is_holiday`, `holiday_name`, `is_tet_period`, `season_index` |
| `dim_month` | month | `month_key` | `month_start`, `month_end`, `days_in_month`, quarter, year, `is_tet_month` |
| `map_category` | source system × raw code × validity start | `(source_system, raw_code, valid_from)` | standard `category_id`, `valid_to`, note |
| `map_creator_identity` | source system × source key | `(source_system, source_key)` | standard `creator_id` (empty when unmatched), `is_matched`, `first_seen_at`, `last_seen_at` |

`dim_video` keeps the business key `creator_id` rather than a version key, because a video belongs to the creator, not to one version of the creator; the daily facts resolve the version on each day.

### 3.3 Creator history: SCD Type 2 with graduation versions

![SCD Type 2 timeline of one creator](docs/diagrams/scd2-timeline.png)

*Figure 3. Creator CR000123: NEW for 90 days, graduated on 30 January, promoted to Tier 1 on 15 February; each fact points to the version valid on its day.*

The CRM overwrites the creator and contract rows, so the warehouse builds the history itself. `dim_creator` has one row per version; `valid_from` is inclusive and `valid_to` exclusive (`2100-01-01` for the open version), and exactly one version per creator has `is_current = true`.

**Tracked attributes.** A new version opens when any of these differs between the latest CRM copy and the current version: `tier`, `contract_status`, `contract_id`, `contract_type`, `province_code`, `country_code`, `payout_method`, `is_deleted`, `primary_category_id`. The CRM state of a creator (`stg_crm_creator_state`) is the creator row joined with its latest contract (latest start date, then latest update), both from the latest CRM copy. The **change day** is the Vietnam day of the later of the two `updated_at` values.

**Segment.** Every version also stores the creator's `segment`: `NEW` while the creator is within 90 days of joining (`joined_date + 90` is the first day outside), otherwise the tier. The 90-day threshold is fixed. A creator who reaches day 90 gets a **graduation version** even though nothing changed in the CRM, so the segment of any day is a simple lookup.

**Rules, in the order of one batch** (`creator_graduation.sql`, `creator_scd2.sql`, `creator_graduation.sql`):

1. *Graduation, first pass.* For every current `NEW` version whose `joined_date + 90` is on or before the batch's Vietnam day, insert a version with `segment = tier` valid from `joined_date + 90` (new key), and close the `NEW` version on the same day (same key, higher `_version`). A creator with a pending CRM change dated on or before the graduation day is skipped here and handled in the third step, so the two changes are applied in date order.
2. *New creators.* A creator not yet in `dim_creator` gets a first version from `joined_date`, with `segment = NEW`.
3. *Changes.* For every creator whose CRM state differs from the current version (`stg_crm_creator_change`): if the change day is after the current version's start, a new version opens on the change day with a new key `max(creator_key) + row_number()`, and the current version is closed on the change day (`valid_to = change day`, `is_current = false`, higher `_version`). If the change day is on or before the current version's start, the current version is corrected in place (same key, higher `_version`).
4. *Graduation, second pass.* The same as step 1, now that pending changes are applied.
5. *Personal data.* The CRM creator rows of the batch are written to `dim_creator_pii`.

`OPTIMIZE TABLE dim_creator FINAL` merges the versions at the end of each graduation pass, so even readers that omit `FINAL` see one row per key.

**Worked example (slide 22, test `test_slide_22_creator_versions`).** CR000123 joined on 1 November 2025 with a Silver contract. On 15 February 2026 the CRM overwrites the contract with Gold. After the batches of 3 February and 3 March the dimension holds three versions:

| `creator_key` | `tier` | `segment` | `valid_from` | `valid_to` | Why |
| --- | --- | --- | --- | --- | --- |
| first | T2 | NEW | 2025-11-01 | 2026-01-30 | First version from the join day |
| second | T2 | T2 | 2026-01-30 | 2026-02-15 | Graduation on day 90 |
| third | T1 | T1 | 2026-02-15 | 2100-01-01 | CRM change on 15 February |

Views of 14 February point to the second key and count as Tier 2; views of 16 February point to the third key and count as Tier 1. The February payout uses the version valid on 1 February (Tier 2), so the creator is not protected in February even though the CRM already says Gold. Slide 22 shows only the last two versions; the graduation version is an addition of the implementation.

A second test creator shows a change before graduation: CR000150 joined on 20 January 2026 as Bronze and moved to Silver on 20 March, while still NEW. The dimension holds T3/NEW from 20 January, T2/NEW from 20 March, and T2/T2 from 20 April (graduation).

### 3.4 Facts

| Table | Grain | Measures | Source | Engine, partition, order key |
| --- | --- | --- | --- | --- |
| `fact_video_daily` | video × day | `views`, `qualified_views` (watched at least 5 s), `completion_sum`, `watch_time` (ms), `impressions`, `clicks`, `likes`, `comments`, `shares`; `creator_key` and `category_id` of the day | S1 `video_daily_stats` full-joined with S2 `impression_daily`, the latest update of each per (video, day) | `ReplacingMergeTree(_version)`, by month, `(video_id, date)` |
| `fact_creator_category_daily` | creator version × category × day | Same measures summed, plus `videos_with_views` | `fact_video_daily` | `ReplacingMergeTree(_version)`, by month, `(creator_key, category_id, date)`; each month rebuilt and swapped as one partition |
| `fact_play_event` | play | `watch_ms`, `video_duration_ms`, `completion_ratio`, `is_qualified`, `is_autoplay`, surface, device, app version (with a sortable number), country | S1 `play_events` (sample) | `ReplacingMergeTree(_ingested_at)`, by month, `(event_date, video_id, play_id)`; duplicates collapse |
| `fact_impression_event` | impression | `is_clicked`, `dwell_ms`, `slot_position`, surface, `model_name`, `model_version`, `experiment_bucket` | S2 `impression` (sample) | `ReplacingMergeTree(_ingested_at)`, by month, `(event_date, video_id, impression_id)` |
| `fact_fraud_audit_version` | creator × traffic day × revision | `account_status`, `source_verdict`, `invalid_traffic_ratio`, `flagged_views`, `reason_code`, `auditor_id`, `recorded_at` | S3 `AuditResults` | `MergeTree`, by month of the traffic day, `(creator_key, traffic_date, recorded_at, revision)`; every revision kept |
| `fact_finance_payout_month` | creator × month | `gross_payout_vnd`, `topup_vnd`, `adjustment_vnd`, `tax_withheld_vnd`, `net_paid_vnd`, `payment_date`, `payment_status`, `bank_ref`, `dss_run_id` | S5 `creator_payout` | `ReplacingMergeTree(_version)`, by month, `(month_key, creator_key)`; each month rebuilt and swapped |
| `fact_fund_budget_month` | month | `fund_vnd`, `reserve_ratio`, `approved_by`, `approved_date` | S5 `fund_budget` | `ReplacingMergeTree(_version)`, `month_key` |
| `fact_capacity_forecast_month` | month × surface | `forecast_impressions` | S2 `capacity_forecast` | `ReplacingMergeTree(_version)`, `(month_key, surface_code)` |

The audit status of a creator-day **as known at a cut-off τ** is the revision with the latest `(recorded_at, revision)` among those with `recorded_at ≤ τ`; a day without any audit by τ is *pending*. This rule is the basis of held views, released views and audit adjustments (§5, Q1, Q2, Q8).

### 3.5 Resolving the creator version of a fact

Every fact that concerns a creator stores `creator_key`. The key is resolved at load time with an `ASOF` join, which picks for each fact row the version with the greatest `valid_from` on or before the fact's day:

```
ASOF LEFT JOIN (SELECT creator_id, valid_from, creator_key FROM dim_creator FINAL) AS k
    ON k.creator_id = s.creator_id AND s.date >= k.valid_from
```

The creator of a play comes from the event, the creator of an impression and of a daily statistic from `dim_video`, the creator of an audit from its creator reference. Finance payouts are keyed with the version valid on the last day of the month. Queries that need a creator's tier, segment or identifier join the fact to `dim_creator` on `creator_key` and therefore see the attribute valid on the fact's day (slide 21: a creator promoted on 15 February has its 14 February views counted as Tier 2 and its 16 February views as Tier 1, test `test_slide_21_views_by_tier_on_the_day`).

### 3.6 Lineage columns

| Column | Present in | Meaning |
| --- | --- | --- |
| `_batch_id` | `raw_*`, `stg_rejected`, every core table that the ETL loads | Batch that copied or loaded the row (`ETL-<as_of>-<n>`) |
| `_ingested_at` | Same | Time the row was copied or loaded (UTC) |
| `_version` | Every `ReplacingMergeTree` table | Version used to pick the latest row |
| `row_key`, `raw_row` | Every `stg_*` view, `stg_rejected` | Source key and the complete raw row as JSON, so a rejected row can be inspected without querying the source |
| `source_updated_at` | `fact_video_daily` | Latest source update of the (video, day) |
| `source_changed_at` | `dim_creator` | Latest CRM update behind the version |
| `first_seen_at`, `last_seen_at` | `map_creator_identity` | When a source identifier was first and last seen |
| `dss_run_id` | `fact_finance_payout_month` | Payout run that Finance paid, closing the loop from model result to payment |

---

## 4. Marts and DSS tables

| Table | One row per | Used for |
| --- | --- | --- |
| `mart_creator_category_month` | creator × category × month | Payout input: gross, fraud, held, released and net views |
| `mart_creator_month` | creator × month | Tier and segment at month start, suspended, videos, last payout, mean payout of the last three months, audit adjustment $a_i$ (frozen at τ, so a snapshot holds every model input) |
| `mart_segment_month` | segment × month | Plan input: $L_s$ (million impressions), $w_s$ (watch seconds per impression), $p_s$ (merit VND per impression at the month's approved rates) |
| `mart_dq_result` | check × snapshot | The six data-quality checks of a snapshot (PASS, WARN, FAIL; only FAIL blocks approval) |
| `dss_run_category_rpm`, `dss_run_creator_category`, `dss_run_creator_payout` | run × category, run × creator × category, run × creator | Payout solver results; `payout_gross_vnd` is $pay_i$ = merit + top-up + $a_i$, and sums to $B$. Every solver run gets a **new** `run_id`; results are never re-written under an old one |
| `dss_exposure_plan_segment` | plan × segment | Plan solver results in slide units: $L_s$, $w_s$, $p_s$, planned $x_s$, band flags, forecast watch time and pay vs last month, forecast top-up, top-up risk |
| `dss_settlement_ledger` | creator × category × day paid | What was paid (views, rate, and G at payment time), for later corrections |
| `dss_kpi_result` | KPI value | All KPIs, one row each |

---

## 5. Queries

These queries show that the schema answers every question of the spec (Q1 to Q15) and supports new analyses without schema changes (X1 to X6). Parameters are written `{name:Type}`. Approval status lives in the application database (§6); the application passes the ids of approved runs and plans as parameters. Every query reaches the creator id, tier, segment, month and category through the star joins: facts join `dim_creator` on `creator_key` (the version valid on the fact's day), `dim_date` on the day (its `month` column) and `dim_category` on `category_id`. Tier and segment at month start are those of the version valid on the month's first day, or of the first version in the month for a creator who joined mid-month.

| ID | Question | Main tables |
| --- | --- | --- |
| Q1 | Monthly payout input per creator × category | `fact_creator_category_daily`, `fact_fraud_audit_version`, `dss_settlement_ledger` → `mart_creator_category_month` |
| Q2 | Monthly payout input per creator, with the audit adjustment | `dim_creator`, `fact_fraud_audit_version`, `fact_finance_payout_month`, `dss_settlement_ledger` → `mart_creator_month` |
| Q3 | Solver input for one policy | marts, `dss_run_category_rpm` (+ policy values from the app database) |
| Q4 | KPIs of a payout run | `dss_run_*` → `dss_kpi_result` |
| Q5 | Compare runs | `dss_kpi_result`, `dss_run_category_rpm` |
| Q6 | Income change by tier and category | `dss_run_creator_payout` |
| Q7 | Explain one creator | marts, `dss_run_*` |
| Q8 | Audit adjustment (explanation) | `dss_settlement_ledger`, `fact_fraud_audit_version` |
| Q9 | Data-quality gate (six checks) | raw, `stg_rejected`, core, marts, `fact_fund_budget_month` → `mart_dq_result` |
| Q10 | Tier-1 churn per quarter | `dim_creator`, `dim_video` |
| Q11 | Export the payout file of an approved run | `dss_run_creator_payout`, `dim_creator` |
| Q12 | Segment baseline | `dim_creator`, `fact_creator_category_daily`, `dss_run_creator_payout` → `mart_segment_month` |
| Q13 | Plan inputs and trade-off table | `mart_segment_month`, `fact_capacity_forecast_month`, `dss_exposure_plan_segment` |
| Q14 | Exposure plan vs actual | `dss_exposure_plan_segment`, `dim_creator`, `fact_creator_category_daily`, `dss_run_creator_payout` |
| Q15 | New-creator cohort | `dim_creator`, `dim_video`, `fact_creator_category_daily`, `dss_run_creator_payout` |
| X1 to X6 | Extra analyses | see §5.3 |

### 5.1 Payout (Pay step)

**Q1. Monthly payout input per creator × category.** Fraud is applied day by day, using the audit as known at snapshot time τ. Days with no audit row are held. Days held in earlier months and audited since are released.

```sql
INSERT INTO mart_creator_category_month
    (snapshot_id, month_key, creator_id, category_code, videos_with_views, videos_published,
     raw_views, gross_qviews, invalid_qviews, held_qviews, blocked_qviews, net_qviews, released_qviews,
     completion_weighted_sum, watch_ms, impressions, clicks, likes, comments, shares, _version)
WITH
audit AS (
    SELECT c.creator_id AS creator_id, a.traffic_date AS traffic_date,
           argMax(a.account_status, (a.recorded_at, a.revision))        AS status,
           argMax(a.invalid_traffic_ratio, (a.recorded_at, a.revision)) AS ivt
    FROM fact_fraud_audit_version AS a
    INNER JOIN dim_creator AS c FINAL USING (creator_key)
    WHERE a.recorded_at <= {tau:DateTime64(3)}
    GROUP BY creator_id, traffic_date
),
daily AS (
    SELECT c.creator_id AS creator_id, k.category_id AS category_code, d.date AS date, t.month AS month_key,
           d.views AS views, d.qualified_views AS qualified_views, d.completion_sum AS completion_sum,
           d.watch_time AS watch_time, d.impressions AS impressions, d.clicks AS clicks, d.likes AS likes,
           d.comments AS comments, d.shares AS shares
    FROM fact_creator_category_daily AS d
    INNER JOIN dim_creator AS c FINAL USING (creator_key)
    INNER JOIN dim_category AS k FINAL USING (category_id)
    INNER JOIN dim_date AS t USING (date)
),
this_month AS (
    SELECT d.creator_id AS creator_id, d.category_code AS category_code,
           sum(d.views)                                                                              AS raw_views,
           sum(d.qualified_views)                                                                    AS gross_qviews,
           sumIf(toDecimal64(d.qualified_views, 0) * a.ivt, a.status IN ('CLEAN', 'FLAGGED'))       AS invalid_qviews,
           sumIf(d.qualified_views, a.status = '')                                                   AS held_qviews,
           sumIf(d.qualified_views, a.status = 'SUSPENDED')                                          AS blocked_qviews,
           sumIf(toDecimal64(d.qualified_views, 0) * (1 - a.ivt), a.status IN ('CLEAN', 'FLAGGED')) AS net_qviews,
           sum(d.completion_sum)  AS completion_weighted_sum,
           sum(d.watch_time)      AS watch_ms,
           sum(d.impressions)     AS impressions,
           sum(d.clicks)          AS clicks,
           sum(d.likes)           AS likes,
           sum(d.comments)        AS comments,
           sum(d.shares)          AS shares
    FROM daily AS d
    LEFT JOIN audit AS a ON a.creator_id = d.creator_id AND a.traffic_date = d.date
    WHERE d.month_key = toYYYYMM({month_start:Date})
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
    INNER JOIN daily AS d
        ON d.creator_id = h.creator_id AND d.category_code = h.category_code AND d.date = h.traffic_date
    INNER JOIN audit AS a ON a.creator_id = h.creator_id AND a.traffic_date = h.traffic_date
    WHERE a.status IN ('CLEAN', 'FLAGGED')
    GROUP BY h.creator_id, h.category_code
),
videos AS (
    SELECT v.creator_id AS creator_id, v.category_id AS category_code, count() AS videos_published
    FROM dim_video AS v FINAL
    INNER JOIN dim_date AS t ON t.date = v.published_date
    WHERE t.month = toYYYYMM({month_start:Date})
    GROUP BY creator_id, category_code
),
with_views AS (
    SELECT c.creator_id AS creator_id, f.category_id AS category_code, uniqExact(f.video_id) AS videos_with_views
    FROM fact_video_daily AS f FINAL
    INNER JOIN dim_creator AS c FINAL USING (creator_key)
    INNER JOIN dim_date AS t USING (date)
    WHERE t.month = toYYYYMM({month_start:Date}) AND f.views > 0
    GROUP BY creator_id, category_code
)
SELECT {snapshot_id:String}, toYYYYMM({month_start:Date}), creator_id, category_code,
       w.videos_with_views, v.videos_published,
       t.raw_views, t.gross_qviews, t.invalid_qviews, t.held_qviews, t.blocked_qviews, t.net_qviews,
       r.released_qviews,
       t.completion_weighted_sum, t.watch_ms, t.impressions, t.clicks, t.likes, t.comments, t.shares,
       toUInt64(toUnixTimestamp64Milli(now64(3)))
FROM this_month AS t
FULL OUTER JOIN released AS r USING (creator_id, category_code)
LEFT JOIN videos AS v USING (creator_id, category_code)
LEFT JOIN with_views AS w USING (creator_id, category_code)
SETTINGS join_use_nulls = 0;
```

**Q2. Monthly payout input per creator.** Uses the creator version valid at month start (or the first version in the month for creators who joined mid-month). The audit adjustment $a_i$ is computed here with the logic of Q8 (ledger and audits as known at τ) and frozen in the snapshot, so rerunning an old run uses exactly the same inputs. Besides last month's payout, it stores the mean payout of the last three months that have a payout, the base of the floor.

```sql
INSERT INTO mart_creator_month
    (snapshot_id, month_key, creator_id, creator_valid_from, tier_at_start, segment_at_start, contract_status_at_start,
     joined_date, is_suspended, clean_days, flagged_days, suspended_days, pending_days,
     videos_published, active_days, categories_count, dominant_category_code, gross_qviews, net_qviews_k,
     impressions, watch_ms, payout_prev_vnd, payout_avg3_vnd, topup_prev_vnd, carry_in_vnd, audit_adjustment_vnd,
     _version)
WITH
version_at_start AS (
    SELECT creator_id,
           min(valid_from)                     AS creator_valid_from,
           argMin(tier, valid_from)            AS tier_at_start,
           argMin(segment, valid_from)         AS segment_at_start,
           argMin(contract_status, valid_from) AS contract_status_at_start,
           argMin(joined_date, valid_from)     AS joined_date
    FROM dim_creator FINAL
    WHERE valid_from <= {month_end:Date} AND valid_to > {month_start:Date}
    GROUP BY creator_id
),
audit AS (
    SELECT c.creator_id AS creator_id, a.traffic_date AS traffic_date,
           argMax(a.account_status, (a.recorded_at, a.revision))        AS status,
           argMax(a.invalid_traffic_ratio, (a.recorded_at, a.revision)) AS ivt
    FROM fact_fraud_audit_version AS a
    INNER JOIN dim_creator AS c FINAL USING (creator_key)
    WHERE a.recorded_at <= {tau:DateTime64(3)} AND a.traffic_date <= {month_end:Date}
    GROUP BY creator_id, traffic_date
),
audit_days AS (
    SELECT creator_id,
           countIf(status = 'CLEAN')     AS clean_days,
           countIf(status = 'FLAGGED')   AS flagged_days,
           countIf(status = 'SUSPENDED') AS suspended_days
    FROM audit
    WHERE traffic_date >= {month_start:Date}
    GROUP BY creator_id
),
activity AS (
    SELECT c.creator_id AS creator_id,
           uniqExact(d.date)                     AS active_days,
           uniqExactIf(d.date, a.status = '')    AS pending_days
    FROM fact_creator_category_daily AS d
    INNER JOIN dim_creator AS c FINAL USING (creator_key)
    INNER JOIN dim_date AS t USING (date)
    LEFT JOIN audit AS a ON a.creator_id = c.creator_id AND a.traffic_date = d.date
    WHERE t.month = toYYYYMM({month_start:Date}) AND d.views > 0
    GROUP BY c.creator_id
),
by_category AS (
    SELECT creator_id,
           sum(videos_published)                  AS videos_published,
           count()                                AS categories_count,
           argMax(category_code, net_qviews_k)    AS dominant_category_code,
           sum(gross_qviews)                      AS gross_qviews,
           sum(net_qviews_k)                      AS total_net_qviews_k,
           sum(impressions)                       AS impressions,
           sum(watch_ms)                          AS watch_ms
    FROM mart_creator_category_month FINAL
    WHERE snapshot_id = {snapshot_id:String}
    GROUP BY creator_id
),
prev_payout AS (
    SELECT c.creator_id                                                AS paid_creator_id,
           countIf(f.month_key = {prev_month_key:UInt32})              AS paid_last_month,
           sumIf(f.gross_payout_vnd, f.month_key = {prev_month_key:UInt32}) AS gross_payout_vnd,
           sumIf(f.topup_vnd, f.month_key = {prev_month_key:UInt32})   AS topup_vnd,
           round(sum(f.gross_payout_vnd) / uniqExact(f.month_key))     AS avg3_payout_vnd
    FROM fact_finance_payout_month AS f
    INNER JOIN dim_creator AS c FINAL USING (creator_key)
    WHERE f.month_key IN (toYYYYMM(addMonths({month_start:Date}, -1)), toYYYYMM(addMonths({month_start:Date}, -2)),
                          toYYYYMM(addMonths({month_start:Date}, -3)))
    GROUP BY c.creator_id
),
prev_run AS (
    SELECT creator_id, carry_out_vnd
    FROM dss_run_creator_payout
    WHERE run_id = {prev_run_id:String}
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
),
adjustment AS (
    SELECT p.creator_id AS creator_id,
           round(sum((if(a.status IN ('CLEAN', 'FLAGGED'), toDecimal64(p.gross_at_payment, 0) * (1 - a.ivt), 0)
                      - p.paid_qviews) / 1000 * ifNull(p.first_rate, 0)))              AS audit_adjustment_vnd
    FROM paid AS p
    INNER JOIN audit AS a ON a.creator_id = p.creator_id AND a.traffic_date = p.traffic_date
    GROUP BY p.creator_id
)
SELECT {snapshot_id:String}, toYYYYMM({month_start:Date}), v.creator_id,
       v.creator_valid_from, v.tier_at_start, v.segment_at_start, v.contract_status_at_start, v.joined_date,
       ad.suspended_days > 0, ad.clean_days, ad.flagged_days, ad.suspended_days, act.pending_days,
       c.videos_published, act.active_days, c.categories_count, c.dominant_category_code,
       c.gross_qviews, c.total_net_qviews_k, c.impressions, c.watch_ms,
       if(p.paid_last_month = 0, NULL, p.gross_payout_vnd),
       if(p.paid_creator_id = '', NULL, p.avg3_payout_vnd),
       if(p.paid_last_month = 0, NULL, p.topup_vnd),
       pr.carry_out_vnd,
       adj.audit_adjustment_vnd,
       toUInt64(toUnixTimestamp64Milli(now64(3)))
FROM version_at_start AS v
LEFT JOIN audit_days  AS ad  ON ad.creator_id = v.creator_id
LEFT JOIN activity    AS act ON act.creator_id = v.creator_id
LEFT JOIN by_category AS c   ON c.creator_id = v.creator_id
LEFT JOIN prev_payout AS p   ON p.paid_creator_id = v.creator_id
LEFT JOIN prev_run    AS pr  ON pr.creator_id = v.creator_id
LEFT JOIN adjustment  AS adj ON adj.creator_id = v.creator_id
SETTINGS join_use_nulls = 0;
```

**Q3. Solver input for one policy.** Engagement bonus, weighted views, eligibility, protection and floor (floor ratio × mean payout of the last three months) per creator × category; then last month's approved RPM; then the frozen audit adjustment $a_i$ of each creator (inside the budget: pay_i = Σ_c r_c · v_ic / 1000 + u_i + a_i, and the floor applies to pay_i). Policy values come from the application database and are passed as parameters.

```sql
SELECT c.creator_id, c.category_code, c.net_qviews_k,
       {bonus_max:Float64} * least(greatest(
           (toFloat64(c.completion_ratio) - {cr_low:Float64}) / ({cr_high:Float64} - {cr_low:Float64}), 0), 1)
                                                                                          AS engagement_bonus_ratio,
       toFloat64(c.net_qviews_k) * (1 + engagement_bonus_ratio)                           AS weighted_qviews_k,
       m.contract_status_at_start = 'ACTIVE' AND NOT m.is_suspended                       AS is_eligible,
       is_eligible AND m.tier_at_start = 'T1' AND m.videos_published >= {min_videos:UInt16}
                   AND ifNull(m.payout_prev_vnd, 0) > 0                                   AS is_protected,
       if(is_protected, ceil({floor_ratio:Float64} * toFloat64(ifNull(m.payout_avg3_vnd, 0))), NULL) AS floor_vnd
FROM mart_creator_category_month AS c FINAL
INNER JOIN mart_creator_month AS m FINAL
    ON m.snapshot_id = c.snapshot_id AND m.creator_id = c.creator_id
WHERE c.snapshot_id = {snapshot_id:String};

SELECT category_code, rpm_vnd AS rpm_prev_vnd
FROM dss_run_category_rpm
WHERE run_id = {prev_run_id:String};

SELECT creator_id, audit_adjustment_vnd
FROM mart_creator_month FINAL
WHERE snapshot_id = {snapshot_id:String} AND audit_adjustment_vnd != 0;
```

**Q4. KPIs of a payout run.** Written in long format: one row per KPI, so a new KPI is a new array element, not a schema change. The category priority rules of the policy arrive as three parallel arrays; `category_rules_broken` counts the rules r_category >= ratio x r_reference that the run's rates break (rules on a category without a rate are skipped).

```sql
INSERT INTO dss_kpi_result
SELECT 'PAYOUT_RUN', run_id, month_key, kv.1, 'ALL', 'ALL', kv.2, kv.3, now64(3)
FROM
(
    SELECT s.run_id AS run_id, s.month_key AS month_key, s.total_payout, s.total_topup,
           s.floor_violations, s.protected_creators, s.creators_paid, s.creators_topped_up,
           {distributable_vnd:Float64} AS distributable, c.category_rules_broken, c.max_rpm_change,
           c.max_rate_cut, c.max_rate_rise
    FROM
    (
        SELECT run_id, any(month_key) AS month_key,
               toFloat64(sum(payout_gross_vnd))                                          AS total_payout,
               toFloat64(sum(topup_vnd_exact))                                           AS total_topup,
               countIf(is_protected AND payout_gross_vnd < ifNull(floor_vnd, 0))         AS floor_violations,
               countIf(is_protected)                                                     AS protected_creators,
               countIf(payout_gross_vnd > 0)                                             AS creators_paid,
               countIf(topup_vnd_exact > 0)                                              AS creators_topped_up
        FROM dss_run_creator_payout
        WHERE run_id = {run_id:String}
        GROUP BY run_id
    ) AS s
    INNER JOIN
    (
        SELECT run_id,
               mapFromArrays(groupArray(category_code), groupArray(toFloat64(rpm_vnd)))  AS rates,
               arrayCount((cat, ref, k) -> has(mapKeys(rates), cat) AND has(mapKeys(rates), ref)
                          AND rates[cat] < k * rates[ref] - 0.01,
                          {rule_category:Array(String)}, {rule_reference:Array(String)}, {rule_ratio:Array(Float64)})
                                                                                         AS category_rules_broken,
               maxIf(abs(toFloat64(rpm_vnd) / toFloat64(rpm_prev_vnd) - 1), rpm_prev_vnd > 0) AS max_rpm_change,
               maxIf(greatest(1 - toFloat64(rpm_vnd) / toFloat64(rpm_prev_vnd), 0), rpm_prev_vnd > 0) AS max_rate_cut,
               maxIf(greatest(toFloat64(rpm_vnd) / toFloat64(rpm_prev_vnd) - 1, 0), rpm_prev_vnd > 0) AS max_rate_rise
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
    ('category_rules_broken', toFloat64(category_rules_broken), 'count'),
    ('max_rpm_change',     max_rpm_change,                      'ratio'),
    ('max_rate_cut',       max_rate_cut,                        'ratio'),
    ('max_rate_rise',      max_rate_rise,                       'ratio'),
    ('total_topup_vnd',    total_topup,                         'vnd'),
    ('creators_topped_up', toFloat64(creators_topped_up),       'count')
] AS kv;
```

**Q5. Compare runs of a month** (KPI table, then RPM table). The application passes the run ids of the month and adds each run's scenario name. The RPM table also carries the weighted views $V_c$ of each run and of last month's approved run (`prev_run_id`, 0 without one), so a rate change can be read against the change in views.

```sql
SELECT kpi_name, object_id AS run_id, value
FROM dss_kpi_result
WHERE object_type = 'PAYOUT_RUN' AND object_id IN {run_ids:Array(String)} AND dimension_name = 'ALL'
ORDER BY kpi_name, run_id;

SELECT r.category_code AS category_code, r.run_id AS run_id, r.rpm_prev_vnd AS rpm_prev_vnd, r.rpm_vnd AS rpm_vnd,
       round(toFloat64(r.rpm_vnd) / toFloat64(r.rpm_prev_vnd) - 1, 4) AS rpm_change,
       r.weighted_qviews_k AS weighted_qviews_k, p.weighted_qviews_k AS weighted_qviews_prev_k
FROM dss_run_category_rpm AS r
LEFT JOIN
(
    SELECT category_code, weighted_qviews_k
    FROM dss_run_category_rpm
    WHERE run_id = {prev_run_id:String}
) AS p ON p.category_code = r.category_code
WHERE r.run_id IN {run_ids:Array(String)}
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

**Q7. Explain one creator's payout.** The floor $F_i$ of a protected creator is shown with its base, the mean pay of the paid months among the last three (`payout_avg3_vnd`).

```sql
SELECT c.category_code AS category_code,
       m.gross_qviews AS gross_qviews, m.invalid_qviews, m.held_qviews, m.blocked_qviews, m.released_qviews,
       m.net_qviews_k AS net_qviews_k, m.completion_ratio,
       c.engagement_bonus_ratio AS engagement_bonus_ratio, c.weighted_qviews_k AS weighted_qviews_k, rpm.rpm_vnd, c.merit_vnd_exact AS merit_vnd_exact,
       p.topup_vnd_exact, p.topup_reason, p.audit_adjustment_vnd,
       p.payout_gross_vnd, p.payout_net_vnd, p.payout_prev_vnd AS payout_prev_vnd,
       p.is_protected, p.floor_vnd, cm.payout_avg3_vnd AS payout_avg3_vnd
FROM dss_run_creator_category AS c
INNER JOIN dss_run_category_rpm AS rpm ON rpm.run_id = c.run_id AND rpm.category_code = c.category_code
INNER JOIN dss_run_creator_payout AS p ON p.run_id = c.run_id AND p.creator_id = c.creator_id
LEFT JOIN mart_creator_category_month AS m FINAL
    ON m.snapshot_id = {snapshot_id:String} AND m.creator_id = c.creator_id AND m.category_code = c.category_code
LEFT JOIN mart_creator_month AS cm FINAL
    ON cm.snapshot_id = {snapshot_id:String} AND cm.creator_id = c.creator_id
WHERE c.run_id = {run_id:String} AND c.creator_id = {creator_id:String};
```

**Q8. Audit adjustment.** Days already paid whose audit changed after payment, settled at the rate of their first payment. Views are taken from the ledger (G at payment time), so later corrections of view counts do not leak into the adjustment. Q2 freezes the same value into the snapshot; this query explains it day by day.

```sql
WITH
audit AS (
    SELECT c.creator_id AS creator_id, a.traffic_date AS traffic_date,
           argMax(a.account_status, (a.recorded_at, a.revision))        AS status,
           argMax(a.invalid_traffic_ratio, (a.recorded_at, a.revision)) AS ivt
    FROM fact_fraud_audit_version AS a
    INNER JOIN dim_creator AS c FINAL USING (creator_key)
    WHERE a.recorded_at <= {tau:DateTime64(3)} AND a.traffic_date < {month_start:Date}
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

**Q9. Data-quality gate.** The six checks of the gate, one `UNION ALL` branch each; a check is PASS when its value is at most the threshold, otherwise its severity (WARN or FAIL). Only a FAIL blocks approval. `DQ_LAYERS` counts the failed comparisons among: raw daily-stat rows of the month = core `fact_video_daily` rows + rejected rows; views in `fact_video_daily` = views in `fact_creator_category_daily`; gross = net + invalid + held + blocked in the mart. `DQ_BUDGET` counts the failed conditions among: the month has a Finance budget; the reserve is between 0 and `reserve_max`; the fund is within `fund_change_max` of last month's (when last month has a budget). Checks 1, 2 and 6 are technical and keep fixed limits; the limits of checks 3, 4 and 5 (`unmapped_max`, `reserve_max`, `fund_change_max`, `pending_max`) are business settings from the latest version of `dq_rule_set` in the application database.

```sql
INSERT INTO mart_dq_result
    (check_date, checked_at, snapshot_id, check_id, check_name, target_table, metric_value, threshold, status, details)
SELECT today(), now64(3), {snapshot_id:String}, check_id, check_name, target_table, value, threshold,
       if(value > threshold, severity, 'PASS'), details
FROM
(
    SELECT 'DQ_NO_CREATOR' AS check_id, 'Events without a known creator' AS check_name,
           'stg_rejected' AS target_table, toFloat64(count()) AS value, 0.0 AS threshold, 'WARN' AS severity,
           '' AS details
    FROM stg_rejected FINAL
    WHERE rule_id = 'NO_CREATOR' AND NOT resolved
    UNION ALL
    SELECT 'DQ_LAYERS', 'View counts consistent between layers', 'fact_video_daily',
           toFloat64((l.raw_rows != l.core_rows + l.rejected_rows) + (s.video_views != s.creator_views)
                     + (m.identity_rows > 0)),
           0.0, 'FAIL',
           format('daily-stat rows: raw {} core {} rejected {}; views: video {} creator {}; mart rows off identity {}',
                  toString(l.raw_rows), toString(l.core_rows), toString(l.rejected_rows),
                  toString(s.video_views), toString(s.creator_views), toString(m.identity_rows))
    FROM
    (
        SELECT count() AS raw_rows,
               countIf((video_id, stat_date) IN (SELECT video_id, date FROM fact_video_daily FINAL
                                                 WHERE date BETWEEN {month_start:Date} AND {month_end:Date})) AS core_rows,
               countIf(row_key IN (SELECT row_key FROM stg_rejected FINAL
                                   WHERE source_table = 'video_daily_stats' AND NOT resolved))                AS rejected_rows
        FROM (SELECT DISTINCT lower(trim(video_id)) AS video_id, stat_date,
                              concat(video_id, '|', toString(stat_date)) AS row_key
              FROM raw_va_video_daily_stats
              WHERE stat_date BETWEEN {month_start:Date} AND {month_end:Date})
    ) AS l
    CROSS JOIN
    (
        SELECT (SELECT sum(f.views) FROM fact_video_daily AS f FINAL INNER JOIN dim_date AS t USING (date)
                WHERE t.month = toYYYYMM({month_start:Date}))                                 AS video_views,
               (SELECT sum(d.views) FROM fact_creator_category_daily AS d INNER JOIN dim_date AS t USING (date)
                WHERE t.month = toYYYYMM({month_start:Date}))                                 AS creator_views
    ) AS s
    CROSS JOIN
    (
        SELECT countIf(abs(toFloat64(gross_qviews) - toFloat64(net_qviews) - toFloat64(invalid_qviews)
                           - held_qviews - blocked_qviews) >= 1)                              AS identity_rows
        FROM mart_creator_category_month FINAL
        WHERE snapshot_id = {snapshot_id:String}
    ) AS m
    UNION ALL
    SELECT 'DQ_UNMAPPED', 'Unmapped categories', 'fact_video_daily',
           toFloat64(sumIf(f.views, v.is_category_fallback)) / greatest(sum(f.views), 1), {unmapped_max:Float64}, 'FAIL', ''
    FROM fact_video_daily AS f FINAL
    INNER JOIN dim_video AS v FINAL ON v.video_id = f.video_id
    INNER JOIN dim_date AS t ON t.date = f.date
    WHERE t.month = toYYYYMM({month_start:Date})
    UNION ALL
    SELECT 'DQ_BUDGET', 'Reasonable budget', 'fact_fund_budget_month',
           toFloat64(NOT has_budget)
             + toFloat64(has_budget AND NOT (reserve >= 0 AND reserve <= {reserve_max:Float64}))
             + toFloat64(has_budget AND has_prev AND abs(fund / prev_fund - 1) > {fund_change_max:Float64}),
           0.0, 'FAIL',
           format('fund {} reserve {} last month fund {}; limits: reserve at most {}, change at most {}', toString(fund),
                  toString(reserve), toString(prev_fund), toString({reserve_max:Float64}), toString({fund_change_max:Float64}))
    FROM
    (
        SELECT countIf(month_key = toYYYYMM({month_start:Date})) > 0                                 AS has_budget,
               countIf(month_key = toYYYYMM(subtractMonths({month_start:Date}, 1))) > 0              AS has_prev,
               toFloat64(anyIf(fund_vnd, month_key = toYYYYMM({month_start:Date})))                  AS fund,
               toFloat64(anyIf(reserve_ratio, month_key = toYYYYMM({month_start:Date})))             AS reserve,
               toFloat64(anyIf(fund_vnd, month_key = toYYYYMM(subtractMonths({month_start:Date}, 1)))) AS prev_fund
        FROM fact_fund_budget_month FINAL
    )
    UNION ALL
    SELECT 'DQ_PENDING', 'Pending-audit share', 'mart_creator_category_month',
           toFloat64(sum(held_qviews)) / greatest(sum(gross_qviews), 1), {pending_max:Float64}, 'WARN', ''
    FROM mart_creator_category_month FINAL
    WHERE snapshot_id = {snapshot_id:String}
    UNION ALL
    SELECT 'DQ_RUN_DUPLICATE', 'Duplicate run ids', 'dss_run_creator_payout', toFloat64(count()), 0.0, 'FAIL', ''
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
    SELECT v.creator_id AS creator_id, count() AS videos
    FROM dim_video AS v FINAL
    INNER JOIN dim_date AS t ON t.date = v.published_date
    WHERE t.month = toYYYYMM({quarter_end:Date})
    GROUP BY v.creator_id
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
SELECT p.creator_id, c.handle, c.payout_method,
       p.payout_gross_vnd, toInt64(round(p.topup_vnd_exact)) AS topup_vnd, p.audit_adjustment_vnd, p.payout_net_vnd
FROM dss_run_creator_payout AS p
INNER JOIN dim_creator AS c FINAL ON c.creator_id = p.creator_id
WHERE p.run_id = {run_id:String} AND p.payout_net_vnd > 0 AND c.is_current
ORDER BY p.creator_id;
```

### 5.2 Exposure (Plan and Review steps)

**Q12. Segment baseline.** Segment = `dim_creator.segment` at month start (NEW during the first 90 days after joining, otherwise the tier). Impressions and watch time are the month's traffic; merit comes from the month's approved payout run (`run_id`), so $p_s$ is the pay per impression at the approved rates.

```sql
INSERT INTO mart_segment_month (month_key, segment_code, creators, impressions, watch_time, merit_vnd, _version)
WITH
segment AS (
    SELECT creator_id, argMin(segment, valid_from) AS segment_code
    FROM dim_creator FINAL
    WHERE valid_from <= {month_end:Date} AND valid_to > {month_start:Date}
    GROUP BY creator_id
),
traffic AS (
    SELECT c.creator_id AS creator_id, sum(d.impressions) AS impressions, sum(d.watch_time) AS watch_time
    FROM fact_creator_category_daily AS d
    INNER JOIN dim_creator AS c FINAL USING (creator_key)
    INNER JOIN dim_date AS t USING (date)
    WHERE t.month = toYYYYMM({month_start:Date})
    GROUP BY c.creator_id
),
merit AS (
    SELECT creator_id, sum(merit_vnd_exact) AS merit_vnd
    FROM dss_run_creator_payout
    WHERE run_id = {run_id:String}
    GROUP BY creator_id
)
SELECT toYYYYMM({month_start:Date}), s.segment_code,
       countIf(t.impressions > 0), sum(t.impressions), sum(t.watch_time), round(sum(m.merit_vnd)),
       toUInt64(toUnixTimestamp64Milli(now64(3)))
FROM segment AS s
LEFT JOIN traffic AS t ON t.creator_id = s.creator_id
LEFT JOIN merit   AS m ON m.creator_id = s.creator_id
GROUP BY s.segment_code;
```

**Q13. Plan inputs, then the trade-off table of saved plans.** The first query returns, per segment of the baseline month, $L_s$ (million impressions), $w_s$ (watch seconds per impression) and $p_s$ (VND per impression), with this month's total impressions $T$ (million, the capacity forecast summed over surfaces). The hard limit s_new_max depends on the per-tier bands and share floors of the policy and is computed by the application. The second returns the segment rows of the saved plans; plan parameters (s_new, ψ, upper bands, share floors) come from the application database.

```sql
SELECT s.segment_code,
       s.last_impressions_m,
       s.watch_s_per_impression,
       s.pay_vnd_per_impression,
       c.total_impressions_m
FROM mart_segment_month AS s FINAL
CROSS JOIN (
    SELECT sum(forecast_impressions) / 1000000 AS total_impressions_m
    FROM fact_capacity_forecast_month FINAL
    WHERE month_key = {month_key:UInt32}
) AS c
WHERE s.month_key = {baseline_month_key:UInt32}
ORDER BY s.segment_code;

SELECT plan_id, segment_code, last_impressions_m, planned_impressions_m, change_ratio,
       is_at_lower_band, is_at_upper_band, forecast_watch_time_s, last_pay_vnd, forecast_pay_vnd,
       forecast_topup_vnd, topup_risk
FROM dss_exposure_plan_segment
WHERE plan_id IN {plan_ids:Array(String)}
ORDER BY plan_id, segment_code;
```

**Q14. Exposure plan vs actual.** Segments are those at month start, as in Q12; delivered traffic is the month's impressions per segment in millions, so plan and actual use the same segment definition. The forecast top-up of each segment is compared with the top-up of the approved run. The application passes the approved plan and payout run of the month.

```sql
WITH
segment AS (
    SELECT creator_id, argMin(segment, valid_from) AS segment_code
    FROM dim_creator FINAL
    WHERE valid_from <= {month_end:Date} AND valid_to > {month_start:Date}
    GROUP BY creator_id
),
delivered AS (
    SELECT g.segment_code AS segment_code, sum(d.impressions) / 1000000 AS delivered_m
    FROM fact_creator_category_daily AS d
    INNER JOIN dim_creator AS c FINAL USING (creator_key)
    INNER JOIN dim_date AS t USING (date)
    INNER JOIN segment AS g ON g.creator_id = c.creator_id
    WHERE t.month = toYYYYMM({month_start:Date})
    GROUP BY g.segment_code
),
actual_pay AS (
    SELECT g.segment_code AS segment_code, toFloat64(sum(p.merit_vnd_exact)) AS actual_pay_vnd,
           toFloat64(sum(p.topup_vnd_exact)) AS actual_topup_vnd
    FROM dss_run_creator_payout AS p
    INNER JOIN segment AS g ON g.creator_id = p.creator_id
    WHERE p.run_id = {run_id:String}
    GROUP BY g.segment_code
)
SELECT s.segment_code AS segment_code,
       toFloat64(s.planned_impressions_m)                                   AS planned_m,
       d.delivered_m,
       d.delivered_m / planned_m - 1                                        AS delivery_gap,
       toFloat64(s.forecast_pay_vnd)                                        AS forecast_pay_vnd,
       a.actual_pay_vnd,
       a.actual_pay_vnd / forecast_pay_vnd - 1                              AS forecast_error,
       toFloat64(s.forecast_topup_vnd)                                      AS forecast_topup_vnd,
       a.actual_topup_vnd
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
    SELECT c.creator_id AS creator_id, t.month AS month_key, sum(d.impressions) AS impressions
    FROM fact_creator_category_daily AS d
    INNER JOIN dim_creator AS c FINAL USING (creator_key)
    INNER JOIN dim_date AS t USING (date)
    WHERE c.creator_id IN (SELECT creator_id FROM cohort)
    GROUP BY creator_id, month_key
),
videos AS (
    SELECT v.creator_id AS creator_id, t.month AS month_key, count() AS videos
    FROM dim_video AS v FINAL
    INNER JOIN dim_date AS t ON t.date = v.published_date
    GROUP BY creator_id, month_key
),
income AS (
    SELECT creator_id, month_key, payout_gross_vnd
    FROM dss_run_creator_payout
    WHERE run_id IN {run_ids:Array(String)}
)
SELECT c.creator_id AS creator_id, c.cohort_joined_date,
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
SELECT e.model_version, e.experiment_bucket,
       count()                              AS impressions,
       avg(toUInt8(e.is_clicked))           AS click_rate,
       quantileExact(0.5)(e.dwell_ms)       AS median_dwell_ms,
       uniqExact(c.creator_id)              AS creators_reached
FROM fact_impression_event AS e FINAL
INNER JOIN dim_creator AS c FINAL USING (creator_key)
INNER JOIN dim_date AS t ON t.date = e.event_date
WHERE t.month = toYYYYMM({month_start:Date})
GROUP BY e.model_version, e.experiment_bucket
ORDER BY e.model_version, e.experiment_bucket;
```

**X2. Traffic concentration: share of the top 10% creators and Gini of impressions.**

```sql
WITH
per_creator AS (
    SELECT c.creator_id AS creator_id, toFloat64(sum(d.impressions)) AS impr
    FROM fact_creator_category_daily AS d
    INNER JOIN dim_creator AS c FINAL USING (creator_key)
    INNER JOIN dim_date AS t USING (date)
    WHERE t.month = toYYYYMM({month_start:Date})
    GROUP BY c.creator_id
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
SELECT p.device_type, intDiv(p.app_version_num, 100) AS app_minor_version,
       count()                         AS plays,
       avg(p.completion_ratio)         AS avg_completion,
       avg(toUInt8(p.is_qualified))    AS qualified_share
FROM fact_play_event AS p FINAL
INNER JOIN dim_date AS t ON t.date = p.event_date
WHERE t.month = toYYYYMM({month_start:Date})
GROUP BY p.device_type, app_minor_version
ORDER BY plays DESC
LIMIT 20;
```

**X5. Payout by province** (regional view, using creator attributes not needed by the models).

```sql
SELECT c.province_name AS province_name,
       count()                                          AS creators,
       sum(p.payout_gross_vnd)                          AS total_payout_vnd,
       quantileExact(0.5)(toFloat64(p.payout_gross_vnd)) AS median_payout_vnd
FROM dss_run_creator_payout AS p
INNER JOIN dim_creator AS c FINAL ON c.creator_id = p.creator_id
WHERE p.run_id = {run_id:String} AND c.is_current
GROUP BY c.province_name
ORDER BY total_payout_vnd DESC;
```

**X6. Data freshness: delay between an event and its arrival in the warehouse, per source.** For the events of the selected month, arrival is the cut-off (`as_of`) of the ETL batch that loaded the row, so replayed months show the delay of the simulated batches; for fraud audits it is the time the audit was recorded.

```sql
SELECT 'play_events' AS source,
       quantileExact(0.95)(dateDiff('minute', f.event_at, b.as_of) / 60) AS p95_delay_hours
FROM fact_play_event AS f FINAL
INNER JOIN (SELECT DISTINCT batch_id, as_of FROM etl_batch_count) AS b ON b.batch_id = f._batch_id
WHERE f.event_date BETWEEN {month_start:Date} AND {month_end:Date}
UNION ALL
SELECT 'impressions', quantileExact(0.95)(dateDiff('minute', f.served_at, b.as_of) / 60)
FROM fact_impression_event AS f FINAL
INNER JOIN (SELECT DISTINCT batch_id, as_of FROM etl_batch_count) AS b ON b.batch_id = f._batch_id
WHERE f.event_date BETWEEN {month_start:Date} AND {month_end:Date}
UNION ALL
SELECT 'fraud_audits', quantileExact(0.95)(dateDiff('minute', toDateTime(traffic_date), recorded_at) / 60)
FROM fact_fraud_audit_version
WHERE traffic_date BETWEEN {month_start:Date} AND {month_end:Date};
```

---

## 6. Application database

![Entity-relationship diagram of the application database](docs/diagrams/app-er.png)

*Figure 4. The eight tables of the application database (PostgreSQL) and their references.*

Records that people create, change and approve live in a relational database (PostgreSQL, database `dss`), not in the warehouse. They are few rows, change status often, and need transactions, foreign keys and unique constraints that a column store cannot enforce, in particular "one approved payout run per month" even when two people approve at the same instant. Results with one row per creator stay in the warehouse, where the queries of §5 join them with the facts; the application passes the identifiers of approved runs and plans, and the policy values, to those queries as parameters. The DDL is [dss-app-schema.sql](dss-app-schema.sql).

| Table | One row per | Main columns | Notes |
| --- | --- | --- | --- |
| `app_user` | user | `user_id`, `display_name`, `role` | Roles `ANALYST`, `APPROVER`, `FINANCE` (slide 14). The demo users are `analyst` (Lan), `approver` (Minh) and `finance` (Hoa). |
| `dq_rule_set` | version of the gate's business limits | `version`, `unmapped_max_share`, `reserve_max_ratio`, `fund_change_max_ratio`, `pending_max_share`, `created_by`, `created_at` | Limits of checks 3, 4 and 5 (Q9). A version is never updated; the Approver or Finance saves the next one, and each snapshot records the version it used. |
| `input_snapshot` | frozen month of inputs | `snapshot_id` (`SNAP-yyyymm-nn`), `month_key`, `audit_as_of` (τ), `dq_passed`, `dq_report` (JSON copy of the six gate results, in the order of checks 1 to 6), `dq_rule_version`, `created_by`, `created_at` | A snapshot names the mart rows built by Q1 and Q2 for the month, as known at τ. `dq_passed` is false when any check is FAIL. |
| `policy` | policy version | `policy_id` (`POL-yyyymm`), `version`, `month_key`, `name`; Pay settings `fund_vnd`, `reserve_ratio` (ρ), `distributable_vnd` (B, generated as `round(fund × (1 − ρ))`), `floor_ratio`, `min_videos` (n_min), `edu_multiplier` (μ), `rpm_min_vnd` (r_min), `bonus_max_ratio` (β_max), `cr_low_ratio` (CR_0), `cr_high_ratio` (CR_1), `topup_tolerance` (ε); Plan settings `psi_t1`..`psi_t3` (ψ_s), `upper_band_t1`..`upper_band_t3` (u_s), `min_share_t1`..`min_share_t3` (σ_s), `d_min` (impressions per NEW creator); `created_by`, `created_at` | One versioned policy holds both the Pay and the Plan settings (slide 27). A version is never updated: saving a change inserts the next version. Check constraints keep every ratio in [0, 1] and require CR_0 < CR_1. |
| `payout_run` | payout calculation | `run_id` (`RUN-yyyymm-nnn`), `snapshot_id`, `month_key`, `policy_id`, `policy_version`, `scenario` (`DSS_LP`, `B2_UNIFORM`, `B1_KEEP_RPM`), `solver_status` (`OPTIMAL`, `INFEASIBLE`, `NOT_APPLICABLE` for the baselines), `stage1_topup_vnd` (U*), `stage2_max_rpm_change` (δ), `adjustment_total_vnd`, `budget_vnd` (B_t = fund × (1 − ρ) + last month's reserve), `reserve_in_vnd` (Σ a_i), `solve_time_ms`, `status`, `created_by`, `decided_by`, `decided_at`, `paid_by`, `paid_at` | Statuses `DRAFT`, `SUBMITTED`, `APPROVED`, `REJECTED`, `PAID`. Every calculation is a new row with a new identifier; results are never written again under an old identifier. |
| `exposure_plan` | plan calculation | `plan_id` (`EXP-yyyymm-nn`), `month_key`, `baseline_month_key`, `policy_id`, `policy_version`, `s_new` (derived d_min × N_NEW / T), `new_creators` (N_NEW), `total_impressions_m` (T), `s_new_max`, `distributable_vnd` (B_t, including the reserve carried in), `reserve_in_vnd`, `solver_status` (`OPTIMAL`, `INFEASIBLE`), `watch_time_s`, `forecast_topup_vnd`, `solve_time_ms`, `status`, `created_by`, `decided_by`, `decided_at` | Statuses `DRAFT`, `SUBMITTED`, `APPROVED`, `REJECTED`. The segment rows of the plan are in the warehouse table `dss_exposure_plan_segment`. |
| `decision_log` | status change | `log_id`, `object_type` (`PAYOUT_RUN`, `EXPOSURE_PLAN`), `object_id`, `from_status`, `to_status`, `user_id`, `comment`, `changed_at` | Every submission, approval, rejection and payment is appended; nothing is updated or deleted. The user interface requires a comment, the reason, for a rejection. |
| `month_simulation` | simulated month | `month_key`, `summary` (JSON: active and joined creators, organic and served impressions and views per segment, multipliers, qualified views), `created_by`, `created_at` | Written when the month is run in the simulated world, so that the Recommender page can show what the month delivered after the run. Not used by the models. |

Rules enforced by the database itself, independently of the application code:

- **One approved payout run per month:** a partial unique index on `payout_run (month_key) WHERE status IN ('APPROVED', 'PAID')`. A second approval in the same month fails with a unique-constraint violation, which the API reports as HTTP 409.
- **One approved exposure plan per month:** a partial unique index on `exposure_plan (month_key) WHERE status = 'APPROVED'`.
- **Four-eyes principle:** a check constraint `decided_by IS NULL OR decided_by <> created_by` on runs and plans.
- **Payment bookkeeping:** a check constraint makes `status = 'PAID'` equivalent to `paid_by IS NOT NULL`.
- **Traceability:** `payout_run` and `exposure_plan` reference the exact policy version they used (`FOREIGN KEY (policy_id, policy_version) REFERENCES policy`); `payout_run` references its snapshot.

The rules that depend on roles and on other tables (only the Approver decides, only a submitted item can be decided, an infeasible result cannot be approved, a run can be approved only when its snapshot passed the gate, only Finance pays and only an approved run) are checked by `be/app/workflow.py` and `be/app/payout.py` inside the same transaction that changes the status, with the row locked (`SELECT ... FOR UPDATE`).

---

## Appendix A. Source columns

Taken from the DDL in [sources/](sources/).

| Source table | Columns |
| --- | --- |
| S1 `video_catalog` | `video_id` (text, `v000123456`, primary key), `owner_id` (CRM numeric id), `title`, `category_id` (legacy code), `duration_sec`, `upload_ts` (epoch ms UTC), `visibility`, `lang`, `monetizable`, `removed_ts` (epoch ms, nullable), `updated_ts` (epoch ms UTC; when the catalog row was written, may lag the upload) |
| S1 `play_events` | `event_id` (no unique key), `video_id`, `creator_id` (CRM numeric id), `viewer_hash`, `event_ts` (epoch ms UTC), `watch_sec`, `video_len_sec`, `autoplay`, `surface` (lower case, `foryou`), `device`, `app_ver`, `geo_country`; index on `event_ts` |
| S1 `video_daily_stats` | `video_id`, `stat_date`, `views_total`, `views_5s` (qualified views), `avg_watch_pct` (0 to 100), `watch_sec_total`, `likes`, `comments`, `shares`, `saves`, `follows_gained`, `updated_at` (`TIMESTAMPTZ`); primary key `(video_id, stat_date)`; index on `updated_at` |
| S2 `impression` | `impressionId` (primary key), `requestId`, `videoId` (upper case, `V000123456`), `viewerId`, `surface` (`FOR_YOU`, `SEARCH`, `EXPLORE`, `PROFILE`), `slot`, `servedAt` (`DATETIME(3)`, Vietnam time), `clicked`, `dwellMs`, `model` (JSON: name, version), `exp` (JSON: bucket); a sample of the event log; index on `servedAt` |
| S2 `impression_daily` | `statDate`, `videoId`, `impressions`, `clicks`, `updatedAt` (`DATETIME(3)`, Vietnam time); primary key `(statDate, videoId)`; the full daily rollup of impressions per video |
| S2 `capacity_forecast` | `month` (`CHAR(7)`, `2026-06`), `surface`, `forecastImpr`, `createdAt` (Vietnam time); primary key `(month, surface)` |
| S3 `"AuditResults"` | `"CaseId"`, `"CreatorRef"` (`cr_000123`), `"TrafficDate"` (`INT` `20260901`), `"Verdict"` (`OK`, `SUSPICIOUS`, `BANNED`), `"IvtPct"` (0 to 100), `"FlaggedViews"`, `"Reason"`, `"Revision"`, `"AuditedAtLocal"` (`TIMESTAMP` without zone, Vietnam time), `"Auditor"`; primary key `("CaseId", "Revision")` |
| S4 `creator` | `id` (primary key, `123`), `creator_code` (`CR000123`), `handle`, `display_name` (personal), `gender` (personal; `M`, `Nam`, `F`, `Nữ`), `birth_date` (personal; `1900-01-01` = unknown), `province` (free text), `country` (free text), `joined_at`, `manager_email`, `payout_method`, `updated_at`, `is_deleted` |
| S4 `contract` | `contract_id` (primary key), `creator_id` (CRM numeric id), `tier_name` (`Gold`, `Silver`, `Bronze`), `contract_type`, `status` (`ACTIVE`, `PAUSED`, `ENDED`), `start_date`, `end_date`, `primary_category` (`Education`, `Technology`, ...), `updated_at` |
| S5 `creator_payout` | `period` (`VARCHAR(7)`, `2026-09`), `creator_code`, `gross_amount`, `topup_amount`, `adjustment_amount`, `pit_withheld`, `net_amount`, `payment_date` (`VARCHAR(10)`, `dd/MM/yyyy`), `payment_status`, `bank_ref`, `dss_run_ref`, `updated_at`; primary key `(period, creator_code)` |
| S5 `fund_budget` | `period` (primary key), `fund_amount`, `reserve_pct` (`4` means 4%), `approved_by`, `approved_on` (`dd/MM/yyyy`), `updated_at` |
| S6 `category_mapping` | `source_system`, `raw_code`, `std_category`, `valid_from`, `valid_to`, `note` |
| S6 `holiday_calendar` | `date` (primary key), `holiday_name`, `is_day_off`, `season_index` |
| S6 `province_mapping` | `raw_name`, `province_code`, `province_name` |
| S6 `country_mapping` | `raw_name`, `country_code`, `country_name` |

---

## Changelog

| Version | Date | Changes |
| --- | --- | --- |
| 1.0 | 2026-10-22 | First version: 6 source databases, cleaning rules, 40 tables, queries Q1 to Q15 and X1 to X6 |
| 1.1 | 2026-11-01 | **Fixes:** (a) events of a video not yet known stay in `stg_rejected` (`NO_CREATOR`) and are retried, instead of loading with an empty creator and being counted twice later; check `DQ_NO_CREATOR`. (b) `dss_settlement_ledger` stores `gross_qviews` at payment time and Q8 uses it, so later view corrections no longer change the audit adjustment. (c) Removed `segment_code` from `dss_run_creator_payout` (nothing filled it); Q14 computes segments with the approved plan's tenure threshold. (d) Q14 counts delivered traffic from `fact_impression_event` with the DSS segments. (e) Personal data (display name, gender, birth year) moved to `dim_creator_pii` with restricted access. (f) A recomputed month replaces the whole month partition; `fact_finance_payout_month` is partitioned by month. (g) X1, X4, X6 read event tables with `FINAL` (no duplicate counting). (h) Q1 and Q2 set `join_use_nulls = 0` so pending-audit detection does not depend on server settings. (i) Removed `audit_adjustment_vnd` from `mart_creator_month` (it was written as 0 and patched later); the adjustment comes from Q8 when the run is built. (j) Each solver run gets a new `run_id`; check `DQ_RUN_DUPLICATE`. (k) Audit revisions recorded at the same time are ordered by `revision`. 41 tables |
| 1.2 | 2026-11-02 | **Two databases.** Application records moved out of the warehouse into a relational database (§6): `dss_input_snapshot`, `dss_payout_policy`, `dss_exposure_plan`, `dss_payout_run` and `dss_decision_status_event` are replaced by `input_snapshot`, `payout_policy`, `exposure_plan`, `payout_run` (with a `status` column) and `decision_log` in `dss-app-schema.sql`. "One approved run per month" is now a unique index instead of a data-quality check (`DQ_ONE_APPROVAL` removed). Queries take the ids of approved runs and plans, and policy values, as parameters (Q2, Q3, Q4, Q5, Q6, Q7, Q12, Q13, Q14, Q15); Q11 only exports. Q14 counts delivered traffic from `fact_creator_category_daily` (same numbers, no event scan). Example queries removed from `dw-schema-ddl.sql` (they are in §5). Warehouse: 36 tables; application database: 6 tables |
| 1.3 | 2026-11-09 | **Alignment with the slide deck: real sources, real ETL, surrogate keys.** (a) **Sources.** The six sources are real databases (three PostgreSQL, three MySQL) created from `sources/<database>.sql`. S1 `video_catalog` gains `updated_ts`; S1 `play_events` gains `creator_id` and keeps seconds (`watch_sec`, `video_len_sec`); S1 `video_daily_stats` keeps `watch_sec_total`; S2 gains `impression_daily` (full daily rollup), `capacity_forecast` uses `forecastImpr` and `createdAt`; S5 `fund_budget` gains `updated_at`. Dropped as unused: S2 `quota_applied_daily`, S3 `AccountActions` and `AuditCapacity`. (b) **Acquisition** through ClickHouse PostgreSQL and MySQL database engines (`src_<database>`), as of a cut-off, with a 60-day look-back and an anti-join for large tables and a full copy skipped when unchanged for small tables (§1.3). (c) **raw layer** complete: 15 `raw_*` tables (13 new). **stg layer** as 15 views plus `stg_crm_creator_state`, `stg_crm_creator_change` and `stg_row_status`; `stg_rejected` gains `raw_row`, `resolved` and `_version`, with rules `NO_CREATOR`, `BAD_DATE`, `BAD_CODE`, `BAD_AMOUNT` and automatic retry (§2.4). New bookkeeping table `etl_batch_count`. (d) **Star schema with surrogate keys:** `dim_creator` is keyed by `creator_key`, stores `segment` per version (NEW for 90 days, fixed threshold) and receives a graduation version on day 90; every creator fact (`fact_video_daily`, `fact_creator_category_daily`, `fact_play_event`, `fact_impression_event`, `fact_fraud_audit_version`, `fact_finance_payout_month`) stores `creator_key`, resolved by an `ASOF` join; core uses `category_id`, marts and dss keep `category_code` (same values). `fact_creator_category_daily` gains `clicks` and `comments`. (e) **Dropped tables:** `dim_viewer`, `dim_surface`, `dim_segment`, `dim_audit_status`, `fact_account_action`, `fact_exposure_delivered_daily`, `fact_audit_capacity_month`. (f) **Marts:** `mart_creator_month` gains `creator_valid_from` and `segment_at_start`, and again stores `audit_adjustment_vnd`, now computed by Q2 as known at τ and frozen in the snapshot, so a rerun uses exactly the same inputs; `mart_segment_month` exposes L_s, w_s and p_s in slide units. (g) **Pay model:** the audit adjustment a_i is inside the budget and the floor (`payout_gross_vnd` = merit + top-up + a_i, summing to B). (h) **Plan model:** `dss_exposure_plan_segment` stores L_s, w_s, p_s, x_s, band flags, forecast watch time, forecast pay, forecast top-up and the top-up risk flag; T comes from the capacity forecast (`fact_capacity_forecast_month`). (i) **Quality gate** reduced to the six checks of slide 25: `DQ_NO_CREATOR` (WARN), `DQ_LAYERS` (replaces `DQ_VIEW_IDENTITY` and adds raw = core + rejected), `DQ_UNMAPPED`, `DQ_BUDGET` (new), `DQ_PENDING` (WARN), `DQ_RUN_DUPLICATE`; `DQ_UNMATCHED_ID` folded into `DQ_NO_CREATOR`. (j) **Queries** Q1 to Q15 and X1 to X6 reach creator, tier, segment, month and category through the star joins (`creator_key`, `dim_date`, `dim_category`). (k) **Application database:** `payout_policy` replaced by `policy` holding both Pay and Plan settings (`psi`, `s_new`); roles `ANALYST`, `APPROVER`, `FINANCE`; payout status `PAID` with `paid_by` and `paid_at`; `payout_run.adjustment_total_vnd`; `exposure_plan` references its policy version and stores `total_impressions_m` (T), `watch_time_s` and `forecast_topup_vnd`, while `tenure_threshold_days`, `lambda_max`, `total_impressions_k` and `objective_watch_hours` are removed (threshold fixed at 90 days, upper band fixed at 1.2). Warehouse: 43 tables and 18 views; application database: 6 tables |
| 1.4 | 2026-12-03 | **Application database:** new table `month_simulation` with the stored summary of each simulated month, and `dq_rule_set` listed in §6; `input_snapshot.dq_report` lists the checks in the order 1 to 6. Application database: 8 tables. **Queries:** Q4 adds the KPIs `max_rate_cut`, `max_rate_rise`, `total_topup_vnd` and `creators_topped_up` (11 KPIs); Q5 returns the weighted views per category of each run and of last month's approved run (parameter `prev_run_id`); Q7 returns `is_protected`, `floor_vnd` and `payout_avg3_vnd`; Q11 rounds `topup_vnd` to whole VND; Q14 adds `forecast_topup_vnd` and `actual_topup_vnd`; Q15 names its first column `creator_id`; X5 groups by province name; X6 measures the delay for the events of the selected month against the cut-off of the loading batch |
