-- Data warehouse DDL 1.3: Creator Resource Allocation DSS
-- Companion to dw-schema.md. Layers: raw (copy of the source tables) -> stg (views that clean and standardize)
-- -> core (star schema) -> mart -> dss. The ETL (be/app/etl.py, be/app/etl_sql) loads raw, stg_rejected and core.

-- ===================================================================================================
-- raw: one table per source table, source columns with the types ClickHouse reads, append-only.
-- ===================================================================================================

CREATE TABLE raw_va_video_catalog
(
    video_id        String,
    owner_id        Nullable(Int64),
    title           Nullable(String),
    category_id     Nullable(String),
    duration_sec    Nullable(Int32),
    upload_ts       Nullable(Int64),                -- epoch ms UTC
    visibility      Nullable(String),
    lang            Nullable(String),
    monetizable     Nullable(UInt8),
    removed_ts      Nullable(Int64),
    updated_ts      Int64,
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (_batch_id, video_id);

CREATE TABLE raw_va_play_events
(
    event_id        String,
    video_id        Nullable(String),
    creator_id      Nullable(Int64),
    viewer_hash     Nullable(String),
    event_ts        Nullable(Int64),                -- epoch ms UTC
    watch_sec       Nullable(Int32),
    video_len_sec   Nullable(Int32),
    autoplay        Nullable(UInt8),
    surface         Nullable(String),
    device          Nullable(String),
    app_ver         Nullable(String),
    geo_country     Nullable(String),
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (_batch_id, event_id);

CREATE TABLE raw_va_video_daily_stats
(
    video_id        String,
    stat_date       Date,
    views_total     Nullable(Int64),
    views_5s        Nullable(Int64),
    avg_watch_pct   Nullable(Decimal(5, 2)),        -- 0 to 100
    watch_sec_total Nullable(Int64),
    likes           Nullable(Int64),
    comments        Nullable(Int64),
    shares          Nullable(Int64),
    saves           Nullable(Int64),
    follows_gained  Nullable(Int64),
    updated_at      DateTime64(6),                  -- UTC
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (_batch_id, video_id, stat_date);

CREATE TABLE raw_cd_impression
(
    impressionId    String,
    requestId       Nullable(String),
    videoId         Nullable(String),
    viewerId        Nullable(String),
    surface         Nullable(String),
    slot            Nullable(Int32),
    servedAt        Nullable(DateTime),             -- Vietnam time
    clicked         Nullable(Int8),
    dwellMs         Nullable(Int32),
    model           Nullable(String),               -- JSON
    exp             Nullable(String),               -- JSON
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (_batch_id, impressionId);

CREATE TABLE raw_cd_impression_daily
(
    statDate        Date32,
    videoId         String,
    impressions     Nullable(Int64),
    clicks          Nullable(Int64),
    updatedAt       Nullable(DateTime),             -- Vietnam time
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (_batch_id, videoId, statDate);

CREATE TABLE raw_cd_capacity_forecast
(
    month           String,                         -- 2026-06
    surface         String,
    forecastImpr    Nullable(Int64),
    createdAt       Nullable(DateTime),             -- Vietnam time
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (_batch_id, month, surface);

CREATE TABLE raw_ts_audit_results
(
    CaseId          String,
    CreatorRef      Nullable(String),               -- cr_000123
    TrafficDate     Nullable(Int32),                -- 20260901
    Verdict         Nullable(String),
    IvtPct          Nullable(Decimal(5, 2)),        -- percent
    FlaggedViews    Nullable(Int64),
    Reason          Nullable(String),
    Revision        Int32,
    AuditedAtLocal  Nullable(DateTime64(6)),        -- Vietnam time
    Auditor         Nullable(String),
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (_batch_id, CaseId, Revision);

CREATE TABLE raw_crm_creator
(
    id              Int32,
    creator_code    Nullable(String),
    handle          Nullable(String),
    display_name    Nullable(String),
    gender          Nullable(String),
    birth_date      Nullable(Date32),
    province        Nullable(String),
    country         Nullable(String),
    joined_at       Nullable(DateTime),             -- Vietnam time
    manager_email   Nullable(String),
    payout_method   Nullable(String),
    updated_at      DateTime,                       -- Vietnam time
    is_deleted      Int8,
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (_batch_id, id);

CREATE TABLE raw_crm_contract
(
    contract_id      String,
    creator_id       Nullable(Int32),
    tier_name        Nullable(String),
    contract_type    Nullable(String),
    status           Nullable(String),
    start_date       Nullable(Date32),
    end_date         Nullable(Date32),
    primary_category Nullable(String),
    updated_at       DateTime,                      -- Vietnam time
    _batch_id        String,
    _ingested_at     DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (_batch_id, contract_id);

CREATE TABLE raw_fin_creator_payout
(
    period            String,                       -- 2026-09
    creator_code      String,
    gross_amount      Nullable(String),             -- source DECIMAL read as text
    topup_amount      Nullable(String),
    adjustment_amount Nullable(String),
    pit_withheld      Nullable(String),
    net_amount        Nullable(String),
    payment_date      Nullable(String),             -- dd/MM/yyyy
    payment_status    Nullable(String),
    bank_ref          Nullable(String),
    dss_run_ref       Nullable(String),
    updated_at        DateTime,                     -- Vietnam time
    _batch_id         String,
    _ingested_at      DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (_batch_id, period, creator_code);

CREATE TABLE raw_fin_fund_budget
(
    period          String,
    fund_amount     Nullable(String),
    reserve_pct     Nullable(String),               -- 4 means 4%
    approved_by     Nullable(String),
    approved_on     Nullable(String),               -- dd/MM/yyyy
    updated_at      DateTime,                       -- Vietnam time
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (_batch_id, period);

CREATE TABLE raw_ref_category_mapping
(
    source_system   Nullable(String),
    raw_code        Nullable(String),
    std_category    Nullable(String),
    valid_from      Nullable(Date),
    valid_to        Nullable(Date),
    note            Nullable(String),
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY _batch_id;

CREATE TABLE raw_ref_holiday_calendar
(
    date            Date,
    holiday_name    Nullable(String),
    is_day_off      Nullable(UInt8),
    season_index    Nullable(Decimal(4, 2)),
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (_batch_id, date);

CREATE TABLE raw_ref_province_mapping
(
    raw_name        Nullable(String),
    province_code   Nullable(String),
    province_name   Nullable(String),
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY _batch_id;

CREATE TABLE raw_ref_country_mapping
(
    raw_name        Nullable(String),
    country_code    Nullable(String),
    country_name    Nullable(String),
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY _batch_id;

-- ===================================================================================================
-- stg: rows that cannot load yet (the stg_* views come at the end of this file).
-- ===================================================================================================

CREATE TABLE stg_rejected
(
    source_table    LowCardinality(String),         -- source table name, e.g. play_events
    row_key         String,                         -- source key of the raw row
    rule_id         LowCardinality(String),         -- NO_CREATOR, BAD_DATE, BAD_CODE, BAD_AMOUNT
    reason          String,
    raw_row         String,                         -- JSON of the raw row
    resolved        Bool,
    _batch_id       String,                         -- batch that copied the raw row
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3),  -- when the raw row was copied
    _version        UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY (source_table, row_key, rule_id);

-- ===================================================================================================
-- core: dimensions
-- ===================================================================================================

CREATE TABLE dim_date
(
    date            Date,
    date_key        UInt32,                         -- yyyymmdd
    day_of_month    UInt8,
    day_of_week     UInt8,                          -- 1 = Monday
    month           UInt32,                         -- yyyymm
    month_start     Date,
    quarter         UInt8,
    year            UInt16,
    is_weekend      Bool,
    is_holiday      Bool,
    holiday_name    String,
    is_tet_period   Bool,
    season_index    Decimal(6, 3)                   -- 1.000 = normal day
)
ENGINE = ReplacingMergeTree
ORDER BY date;

CREATE TABLE dim_month
(
    month_key       UInt32,                         -- yyyymm
    month_start     Date,
    month_end       Date,
    days_in_month   UInt8,
    quarter         UInt8,
    year            UInt16,
    is_tet_month    Bool
)
ENGINE = ReplacingMergeTree
ORDER BY month_key;

CREATE TABLE dim_category
(
    category_id     LowCardinality(String),         -- EDU, TECH, MUSIC, ENT, GENERAL
    name            String,
    is_strategic    Bool,                           -- EDU
    is_fallback     Bool,                           -- GENERAL
    display_order   UInt8,
    _version        UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY category_id;

INSERT INTO dim_category VALUES
    ('EDU', 'Education', true, false, 1, 1),
    ('TECH', 'Technology', false, false, 2, 1),
    ('MUSIC', 'Music', false, false, 3, 1),
    ('ENT', 'Entertainment', false, false, 4, 1),
    ('GENERAL', 'General', false, true, 5, 1);

CREATE TABLE map_category
(
    source_system   LowCardinality(String),         -- VIDEO_ANALYTICS, CRM
    raw_code        String,                         -- trimmed, lower case
    category_id     LowCardinality(String),
    valid_from      Date,
    valid_to        Date DEFAULT toDate('2100-01-01'),
    note            String,
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3),
    _version        UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY (source_system, raw_code, valid_from);

CREATE TABLE map_creator_identity
(
    source_system   LowCardinality(String),         -- VIDEO_ANALYTICS, TRUST_SAFETY, CRM, FINANCE
    source_key      String,                         -- '123', 'cr_000123', 'CR000123'
    creator_id      String,                         -- '' when unmatched
    is_matched      Bool,
    first_seen_at   DateTime64(3, 'UTC'),
    last_seen_at    DateTime64(3, 'UTC'),
    _version        UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY (source_system, source_key);

CREATE TABLE dim_creator                            -- SCD type 2: one row per creator version
(
    creator_key           UInt64,                   -- surrogate key, the facts point to it
    creator_id            String,                   -- CR000123
    tier                  LowCardinality(String),   -- T1, T2, T3
    segment               LowCardinality(String),   -- NEW for the first 90 days, then the tier
    valid_from            Date,
    valid_to              Date DEFAULT toDate('2100-01-01'),  -- exclusive
    is_current            Bool,
    crm_internal_id       UInt64,
    handle                String,
    contract_id           String,
    contract_type         LowCardinality(String),
    contract_status       LowCardinality(String),   -- ACTIVE, PAUSED, TERMINATED
    contract_start_date   Nullable(Date),
    contract_end_date     Nullable(Date),
    primary_category_id   LowCardinality(String),
    joined_at             DateTime64(3, 'UTC'),
    joined_date           Date,                     -- Vietnam day
    province_code         LowCardinality(String),
    province_name         String,
    country_code          LowCardinality(String),
    partner_manager       String,
    payout_method         LowCardinality(String),   -- BANK, EWALLET
    is_deleted            Bool,
    source_changed_at     DateTime64(3, 'UTC'),
    _batch_id             String,
    _ingested_at          DateTime64(3, 'UTC') DEFAULT now64(3),
    _version              UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY creator_key;

CREATE TABLE dim_creator_pii                        -- personal data, restricted access
(
    creator_id            String,
    display_name          String,
    gender                LowCardinality(String),   -- MALE, FEMALE, UNKNOWN
    birth_year            Nullable(UInt16),
    _batch_id             String,
    _ingested_at          DateTime64(3, 'UTC') DEFAULT now64(3),
    _version              UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY creator_id;

CREATE TABLE dim_video
(
    video_id              String,
    creator_id            String,
    title                 String,
    raw_category_code     String,
    category_id           LowCardinality(String),
    is_category_fallback  Bool,                     -- unknown code mapped to GENERAL
    duration_ms           UInt32,
    language_code         LowCardinality(String),
    published_at          DateTime64(3, 'UTC'),
    published_date        Date,
    video_status          LowCardinality(String),   -- PUBLIC, PRIVATE, REMOVED
    is_monetizable        Bool,
    removed_at            Nullable(DateTime64(3, 'UTC')),
    _batch_id             String,
    _ingested_at          DateTime64(3, 'UTC') DEFAULT now64(3),
    _version              UInt64                    -- source updated_ts
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY video_id;

-- ===================================================================================================
-- core: facts. creator_key is the dim_creator version valid on the fact's day.
-- ===================================================================================================

CREATE TABLE fact_play_event
(
    event_date          Date,                       -- Vietnam day
    event_at            DateTime64(3, 'UTC'),
    play_id             String,
    video_id            String,
    creator_key         UInt64,
    category_id         LowCardinality(String),
    viewer_id           String,
    surface_code        LowCardinality(String),
    device_type         LowCardinality(String),
    app_version         LowCardinality(String),
    app_version_num     UInt32,                     -- 1.10.2 -> 11002, sortable
    country_code        LowCardinality(String),
    watch_ms            UInt32,
    video_duration_ms   UInt32,
    completion_ratio    Float32,
    is_qualified        Bool,                       -- watch_ms >= 5000
    is_autoplay         Bool,
    _batch_id           String,
    _ingested_at        DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = ReplacingMergeTree(_ingested_at)
PARTITION BY toYYYYMM(event_date)
ORDER BY (event_date, video_id, play_id);

CREATE TABLE fact_impression_event
(
    event_date          Date,
    served_at           DateTime64(3, 'UTC'),
    impression_id       String,
    request_id          String,
    video_id            String,
    creator_key         UInt64,
    category_id         LowCardinality(String),
    viewer_id           String,
    surface_code        LowCardinality(String),
    slot_position       UInt16,
    is_clicked          Bool,
    dwell_ms            UInt32,
    model_name          LowCardinality(String),
    model_version       LowCardinality(String),
    experiment_bucket   LowCardinality(String),
    _batch_id           String,
    _ingested_at        DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = ReplacingMergeTree(_ingested_at)
PARTITION BY toYYYYMM(event_date)
ORDER BY (event_date, video_id, impression_id);

CREATE TABLE fact_video_daily
(
    date                Date,
    video_id            String,
    creator_key         UInt64,
    category_id         LowCardinality(String),
    views               UInt64,
    qualified_views     UInt64,                     -- watched at least 5 s
    completion_sum      Decimal(20, 4),             -- completion ratio x views
    watch_time          UInt64,                     -- ms
    impressions         UInt64,
    clicks              UInt64,
    likes               UInt64,
    comments            UInt64,
    shares              UInt64,
    source_updated_at   DateTime64(3, 'UTC'),
    _batch_id           String,
    _ingested_at        DateTime64(3, 'UTC') DEFAULT now64(3),
    _version            UInt64                      -- latest source update, ms
)
ENGINE = ReplacingMergeTree(_version)
PARTITION BY toYYYYMM(date)
ORDER BY (video_id, date);

CREATE TABLE fact_creator_category_daily             -- 1 row = 1 creator version x 1 category x 1 day
(
    creator_key         UInt64,
    category_id         LowCardinality(String),
    date                Date,
    views               UInt64,
    qualified_views     UInt64,
    watch_time          UInt64,                     -- ms
    impressions         UInt64,
    likes               UInt64,
    shares              UInt64,
    completion_sum      Decimal(20, 4),
    videos_with_views   UInt32,
    clicks              UInt64,
    comments            UInt64,
    _batch_id           String,
    _ingested_at        DateTime64(3, 'UTC') DEFAULT now64(3),
    _version            UInt64
)
ENGINE = ReplacingMergeTree(_version)
PARTITION BY toYYYYMM(date)
ORDER BY (creator_key, category_id, date);

CREATE TABLE fact_fraud_audit_version                -- every revision kept
(
    traffic_date            Date,
    creator_key             UInt64,
    recorded_at             DateTime64(3, 'UTC'),
    revision                UInt16,
    case_id                 String,
    account_status          LowCardinality(String),  -- CLEAN, FLAGGED, SUSPENDED
    source_verdict          LowCardinality(String),  -- OK, SUSPICIOUS, BANNED
    invalid_traffic_ratio   Decimal(9, 6),
    flagged_views           UInt64,
    reason_code             LowCardinality(String),
    auditor_id              LowCardinality(String),
    _batch_id               String,
    _ingested_at            DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(traffic_date)
ORDER BY (creator_key, traffic_date, recorded_at, revision);

CREATE TABLE fact_finance_payout_month
(
    month_key           UInt32,
    creator_key         UInt64,                     -- version valid on the month's last day
    gross_payout_vnd    Decimal(18, 0),
    topup_vnd           Decimal(18, 0),
    adjustment_vnd      Decimal(18, 0),
    tax_withheld_vnd    Decimal(18, 0),
    net_paid_vnd        Decimal(18, 0),
    payment_date        Nullable(Date),
    payment_status      LowCardinality(String),     -- PAID, FAILED, ON_HOLD
    bank_ref            String,
    dss_run_id          String,
    _batch_id           String,
    _ingested_at        DateTime64(3, 'UTC') DEFAULT now64(3),
    _version            UInt64
)
ENGINE = ReplacingMergeTree(_version)
PARTITION BY month_key
ORDER BY (month_key, creator_key);

CREATE TABLE fact_fund_budget_month
(
    month_key           UInt32,
    fund_vnd            Decimal(18, 0),
    reserve_ratio       Decimal(9, 6),
    approved_by         String,
    approved_date       Nullable(Date),
    _batch_id           String,
    _ingested_at        DateTime64(3, 'UTC') DEFAULT now64(3),
    _version            UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY month_key;

CREATE TABLE fact_capacity_forecast_month
(
    month_key               UInt32,
    surface_code            LowCardinality(String),
    forecast_impressions    UInt64,
    _batch_id               String,
    _ingested_at            DateTime64(3, 'UTC') DEFAULT now64(3),
    _version                UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY (month_key, surface_code);

-- ===================================================================================================
-- mart and dss
-- ===================================================================================================

CREATE TABLE mart_creator_category_month
(
    snapshot_id              String,
    month_key                UInt32,
    creator_id               String,
    category_code            LowCardinality(String),
    videos_with_views        UInt32,
    videos_published         UInt32,
    raw_views                UInt64,
    gross_qviews             UInt64,                -- G
    invalid_qviews           Decimal(18,4),         -- G x ratio on payable days
    held_qviews              UInt64,                -- days pending audit
    blocked_qviews           UInt64,                -- SUSPENDED days
    net_qviews               Decimal(18,4),         -- payable, month m
    released_qviews          Decimal(18,4),         -- earlier held days now payable
    net_qviews_k             Decimal(18,7) MATERIALIZED (net_qviews + released_qviews) / 1000,
    completion_weighted_sum  Decimal(20,4),
    completion_ratio         Decimal(9,6) MATERIALIZED if(raw_views = 0, 0, toFloat64(completion_weighted_sum) / raw_views),
    watch_ms                 UInt64,
    impressions              UInt64,
    clicks                   UInt64,
    likes                    UInt64,
    comments                 UInt64,
    shares                   UInt64,
    _version                 UInt64
)
ENGINE = ReplacingMergeTree(_version)
PARTITION BY month_key
ORDER BY (snapshot_id, creator_id, category_code);

CREATE TABLE mart_creator_month
(
    snapshot_id              String,
    month_key                UInt32,
    creator_id               String,
    creator_valid_from       Date,                  -- dim_creator version at month start
    tier_at_start            LowCardinality(String),
    segment_at_start         LowCardinality(String),  -- NEW, T1, T2, T3
    contract_status_at_start LowCardinality(String),
    joined_date              Date,
    is_suspended             Bool,
    clean_days               UInt8,
    flagged_days             UInt8,
    suspended_days           UInt8,
    pending_days             UInt8,
    videos_published         UInt32,
    active_days              UInt8,
    categories_count         UInt8,
    dominant_category_code   LowCardinality(String),
    gross_qviews             UInt64,
    net_qviews_k             Decimal(18,7),
    impressions              UInt64,
    watch_ms                 UInt64,
    payout_prev_vnd          Nullable(Decimal(18,0)),  -- NULL = no payout last month
    payout_avg3_vnd          Nullable(Decimal(18,0)),  -- mean payout of the last three months with a payout
    topup_prev_vnd           Nullable(Decimal(18,0)),
    carry_in_vnd             Decimal(18,0),
    audit_adjustment_vnd     Decimal(18,0),         -- a_i: earlier paid days whose audit changed by tau (Q8)
    _version                 UInt64
)
ENGINE = ReplacingMergeTree(_version)
PARTITION BY month_key
ORDER BY (snapshot_id, creator_id);

CREATE TABLE mart_segment_month
(
    month_key                UInt32,
    segment_code             LowCardinality(String),  -- segment at month start
    creators                 UInt32,
    impressions              UInt64,
    watch_time               UInt64,                -- ms
    merit_vnd                Decimal(18,0),         -- at the month's approved rates
    last_impressions_m       Decimal(18,6) MATERIALIZED impressions / 1000000,                                  -- L_s
    watch_s_per_impression   Decimal(18,6) MATERIALIZED if(impressions = 0, 0, watch_time / 1000 / impressions),     -- w_s
    pay_vnd_per_impression   Decimal(18,6) MATERIALIZED if(impressions = 0, 0, toFloat64(merit_vnd) / impressions),  -- p_s
    _version                 UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY (month_key, segment_code);

CREATE TABLE mart_dq_result
(
    check_date      Date,
    checked_at      DateTime64(3, 'UTC'),
    snapshot_id     String,
    check_id        LowCardinality(String),
    check_name      String,
    target_table    LowCardinality(String),
    metric_value    Float64,
    threshold       Float64,
    status          LowCardinality(String),         -- PASS, WARN, FAIL
    details         String
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(check_date)
ORDER BY (check_date, check_id, checked_at);

CREATE TABLE dss_exposure_plan_segment
(
    plan_id                  String,
    segment_code             LowCardinality(String),
    last_impressions_m       Decimal(18,6),         -- L_s
    watch_s_per_impression   Decimal(18,6),         -- w_s
    pay_vnd_per_impression   Decimal(18,6),         -- p_s
    planned_impressions_m    Decimal(18,6),         -- x_s
    change_ratio             Decimal(9,6),          -- x_s / L_s - 1
    is_at_lower_band         Bool,
    is_at_upper_band         Bool,
    forecast_watch_time_s    Decimal(20,3),         -- w_s x_s
    last_pay_vnd             Decimal(18,0),         -- p_s L_s
    forecast_pay_vnd         Decimal(18,0),         -- p_s x_s
    forecast_topup_vnd       Decimal(18,0),
    topup_risk               Bool                   -- T1 only: x_T1 below 90% of L_T1
)
ENGINE = MergeTree
ORDER BY (plan_id, segment_code);

CREATE TABLE dss_run_category_rpm
(
    run_id              String,
    category_code       LowCardinality(String),
    rpm_vnd             Decimal(18,4),              -- r_c
    rpm_prev_vnd        Decimal(18,4),
    weighted_qviews_k   Decimal(18,7),              -- W_c
    merit_vnd_exact     Decimal(24,6),
    creators_paid       UInt32
)
ENGINE = MergeTree
ORDER BY (run_id, category_code);

CREATE TABLE dss_run_creator_category
(
    run_id                  String,
    creator_id              String,
    category_code           LowCardinality(String),
    engagement_bonus_ratio  Decimal(9,6),           -- beta
    weighted_qviews_k       Decimal(18,7),          -- W_ic
    merit_vnd_exact         Decimal(24,6)
)
ENGINE = MergeTree
ORDER BY (run_id, creator_id, category_code);

CREATE TABLE dss_run_creator_payout
(
    run_id                  String,
    month_key               UInt32,
    creator_id              String,
    tier_at_start           LowCardinality(String),
    dominant_category_code  LowCardinality(String),
    is_eligible             Bool,
    is_protected            Bool,
    floor_vnd               Nullable(Decimal(18,0)),
    merit_vnd_exact         Decimal(24,6),
    topup_vnd_exact         Decimal(24,6),
    payout_gross_vnd        Decimal(18,0),          -- pay_i = merit + top-up + audit adjustment; sums to B
    audit_adjustment_vnd    Decimal(18,0),          -- a_i, from the snapshot
    carry_in_vnd            Decimal(18,0),
    payout_net_vnd          Decimal(18,0),
    carry_out_vnd           Decimal(18,0),
    payout_prev_vnd         Nullable(Decimal(18,0)),
    change_ratio            Nullable(Decimal(9,6)),
    topup_reason            LowCardinality(String)  -- '' or FLOOR_T1
)
ENGINE = MergeTree
ORDER BY (run_id, creator_id);

CREATE TABLE dss_settlement_ledger                  -- approved payout runs only
(
    run_id              String,
    creator_id          String,
    category_code       LowCardinality(String),
    traffic_date        Date,
    settlement_type     LowCardinality(String),     -- PAID, HELD, RELEASED, ADJUSTED
    qviews_settled      Decimal(18,4),
    gross_qviews        UInt64,                     -- G of the creator-category-day when it was settled
    rate_vnd_per_k      Nullable(Decimal(18,6)),    -- r_c x (1 + beta)
    amount_vnd_exact    Decimal(24,6),
    recorded_at         DateTime64(3, 'UTC')
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(traffic_date)
ORDER BY (creator_id, category_code, traffic_date, recorded_at);

CREATE TABLE dss_kpi_result                         -- long format: new KPIs need no schema change
(
    object_type         LowCardinality(String),     -- PAYOUT_RUN, EXPOSURE_PLAN
    object_id           String,
    month_key           UInt32,
    kpi_name            LowCardinality(String),
    dimension_name      LowCardinality(String),     -- ALL, TIER, CATEGORY, SEGMENT
    dimension_value     LowCardinality(String),
    value               Float64,
    unit                LowCardinality(String),
    calculated_at       DateTime64(3, 'UTC')
)
ENGINE = MergeTree
ORDER BY (month_key, object_type, object_id, kpi_name, dimension_name, dimension_value);

-- ===================================================================================================
-- ETL bookkeeping
-- ===================================================================================================

CREATE TABLE etl_batch_count                        -- rows per source table and layer, one set per batch
(
    batch_id        String,                         -- ETL-<as_of yyyymmddHHMM>-<n>
    as_of           DateTime64(3, 'UTC'),
    layer           LowCardinality(String),         -- raw, rejected, core
    table_name      LowCardinality(String),         -- source table, e.g. video_daily_stats
    row_count       UInt64,
    loaded_at       DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
ORDER BY (as_of, batch_id, table_name, layer);

-- ===================================================================================================
-- stg: one view per raw table. Ids, time, units, codes and text standardized (dw-schema.md section 2).
-- Every view keeps row_key, raw_row, _batch_id and _ingested_at of the raw row, and reject_rule ('' = loads).
-- Time is UTC in *_at columns; days are Vietnam days. Creator ids 123, cr_000123, CR000123 -> CR000123.
-- ===================================================================================================

-- Reference views read the latest copy only.
CREATE VIEW stg_ref_category_mapping AS
SELECT
    upper(trim(ifNull(r.source_system, '')))                         AS source_system,
    lowerUTF8(trim(normalizeUTF8NFC(ifNull(r.raw_code, ''))))        AS raw_code,
    upper(trim(ifNull(r.std_category, '')))                          AS category_id,
    ifNull(r.valid_from, toDate('1970-01-01'))                       AS valid_from,
    ifNull(r.valid_to, toDate('2100-01-01'))                         AS valid_to,
    trim(normalizeUTF8NFC(ifNull(r.note, '')))                       AS note,
    concat(ifNull(r.source_system, ''), '|', ifNull(r.raw_code, '')) AS row_key,
    if(category_id IN (SELECT category_id FROM dim_category), '', 'BAD_CODE') AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_ref_category_mapping
      WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_ref_category_mapping)) AS r;

CREATE VIEW stg_ref_holiday_calendar AS
SELECT
    r.date                                                AS date,
    trim(normalizeUTF8NFC(ifNull(r.holiday_name, '')))    AS holiday_name,
    ifNull(r.is_day_off, 0) = 1                           AS is_day_off,
    ifNull(r.season_index, toDecimal32(1, 2))             AS season_index,
    toString(r.date)                                      AS row_key,
    ''                                                    AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_ref_holiday_calendar
      WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_ref_holiday_calendar)) AS r;

-- match_key: NFC, trimmed, single spaces, lower case; free text from the CRM is matched on the same key.
CREATE VIEW stg_ref_province_mapping AS
SELECT
    lowerUTF8(replaceRegexpAll(trim(normalizeUTF8NFC(ifNull(r.raw_name, ''))), '\\s+', ' ')) AS match_key,
    upper(trim(ifNull(r.province_code, '')))                 AS province_code,
    trim(normalizeUTF8NFC(ifNull(r.province_name, '')))      AS province_name,
    ifNull(r.raw_name, '')                                   AS row_key,
    if(province_code = '', 'BAD_CODE', '')                   AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_ref_province_mapping
      WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_ref_province_mapping)) AS r;

CREATE VIEW stg_ref_country_mapping AS
SELECT
    lowerUTF8(replaceRegexpAll(trim(normalizeUTF8NFC(ifNull(r.raw_name, ''))), '\\s+', ' ')) AS match_key,
    upper(trim(ifNull(r.country_code, '')))                  AS country_code,
    trim(normalizeUTF8NFC(ifNull(r.country_name, '')))       AS country_name,
    ifNull(r.raw_name, '')                                   AS row_key,
    if(country_code = '', 'BAD_CODE', '')                    AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_ref_country_mapping
      WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_ref_country_mapping)) AS r;

CREATE VIEW stg_crm_creator AS
SELECT
    concat('CR', leftPad(toString(r.id), greatest(6, length(toString(r.id))), '0')) AS creator_id,
    toUInt64(r.id)                                              AS crm_internal_id,
    trim(normalizeUTF8NFC(ifNull(r.handle, '')))                AS handle,
    trim(normalizeUTF8NFC(ifNull(r.display_name, '')))          AS display_name,
    multiIf(lowerUTF8(trim(normalizeUTF8NFC(ifNull(r.gender, '')))) IN ('m', 'nam'), 'MALE',
            lowerUTF8(trim(normalizeUTF8NFC(ifNull(r.gender, '')))) IN ('f', 'nữ'), 'FEMALE', 'UNKNOWN') AS gender,
    if(r.birth_date IS NULL OR r.birth_date = toDate32('1900-01-01'), NULL, toYear(r.birth_date)) AS birth_year,
    ifNull(p.province_code, '')                                 AS province_code,
    ifNull(p.province_name, '')                                 AS province_name,
    ifNull(c.country_code, '')                                  AS country_code,
    toTimeZone(toDateTime64(toString(r.joined_at), 3, 'Asia/Ho_Chi_Minh'), 'UTC') AS joined_at,
    toDate(r.joined_at)                                         AS joined_date,
    lowerUTF8(trim(ifNull(r.manager_email, '')))                AS partner_manager,
    upper(trim(ifNull(r.payout_method, '')))                    AS payout_method,
    r.is_deleted = 1                                            AS is_deleted,
    toTimeZone(toDateTime64(toString(r.updated_at), 3, 'Asia/Ho_Chi_Minh'), 'UTC') AS updated_at,
    toString(r.id)                                              AS row_key,
    if(r.joined_at IS NULL, 'BAD_DATE', '')                     AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_crm_creator) AS r
LEFT JOIN (SELECT match_key, any(province_code) AS province_code, any(province_name) AS province_name
           FROM stg_ref_province_mapping WHERE reject_rule = '' GROUP BY match_key) AS p
    ON p.match_key = lowerUTF8(replaceRegexpAll(trim(normalizeUTF8NFC(ifNull(r.province, ''))), '\\s+', ' '))
LEFT JOIN (SELECT match_key, any(country_code) AS country_code
           FROM stg_ref_country_mapping WHERE reject_rule = '' GROUP BY match_key) AS c
    ON c.match_key = lowerUTF8(replaceRegexpAll(trim(normalizeUTF8NFC(ifNull(r.country, ''))), '\\s+', ' '));

CREATE VIEW stg_crm_contract AS
SELECT
    trim(r.contract_id)                                          AS contract_id,
    if(r.creator_id IS NULL, '',
       concat('CR', leftPad(toString(r.creator_id), greatest(6, length(toString(r.creator_id))), '0'))) AS creator_id,
    transform(lowerUTF8(trim(ifNull(r.tier_name, ''))), ['gold', 'silver', 'bronze'], ['T1', 'T2', 'T3'], '') AS tier,
    upper(trim(ifNull(r.contract_type, '')))                     AS contract_type,
    if(upper(trim(ifNull(r.status, ''))) = 'ENDED', 'TERMINATED', upper(trim(ifNull(r.status, '')))) AS contract_status,
    r.start_date                                                 AS contract_start_date,
    r.end_date                                                   AS contract_end_date,
    ifNull(nullIf(m.category_id, ''), 'GENERAL')                 AS primary_category_id,
    toTimeZone(toDateTime64(toString(r.updated_at), 3, 'Asia/Ho_Chi_Minh'), 'UTC') AS updated_at,
    r.contract_id                                                AS row_key,
    multiIf(r.creator_id IS NULL, 'NO_CREATOR', tier = '', 'BAD_CODE', '') AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_crm_contract) AS r
LEFT JOIN (SELECT raw_code, argMax(category_id, valid_from) AS category_id
           FROM map_category FINAL WHERE source_system = 'CRM' GROUP BY raw_code) AS m
    ON m.raw_code = lowerUTF8(trim(normalizeUTF8NFC(ifNull(r.primary_category, ''))));

CREATE VIEW stg_va_video_catalog AS
WITH extract(ifNull(toString(r.owner_id), ''), '[0-9]+') AS owner_digits
SELECT
    lower(trim(r.video_id))                                       AS video_id,
    if(owner_digits = '', '', concat('CR', leftPad(owner_digits, greatest(6, length(owner_digits)), '0'))) AS creator_id,
    trim(normalizeUTF8NFC(ifNull(r.title, '')))                   AS title,
    ifNull(r.category_id, '')                                     AS raw_category_code,
    ifNull(nullIf(m.category_id, ''), 'GENERAL')                  AS category_id,
    ifNull(m.category_id, '') = ''                                AS is_category_fallback,
    toUInt32(ifNull(r.duration_sec, 0) * 1000)                    AS duration_ms,
    lower(trim(ifNull(r.lang, '')))                               AS language_code,
    fromUnixTimestamp64Milli(r.upload_ts, 'UTC')                  AS published_at,
    toDate(published_at, 'Asia/Ho_Chi_Minh')                      AS published_date,
    if(r.removed_ts IS NOT NULL, 'REMOVED', upper(trim(ifNull(r.visibility, '')))) AS video_status,
    ifNull(r.monetizable, 0) = 1                                  AS is_monetizable,
    fromUnixTimestamp64Milli(r.removed_ts, 'UTC')                 AS removed_at,
    toUInt64(r.updated_ts)                                        AS source_updated_ms,
    r.video_id                                                    AS row_key,
    multiIf(r.upload_ts IS NULL, 'BAD_DATE',
            creator_id NOT IN (SELECT creator_id FROM dim_creator), 'NO_CREATOR', '') AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_va_video_catalog) AS r
LEFT JOIN (SELECT raw_code, argMax(category_id, valid_from) AS category_id
           FROM map_category FINAL WHERE source_system = 'VIDEO_ANALYTICS' GROUP BY raw_code) AS m
    ON m.raw_code = lowerUTF8(trim(normalizeUTF8NFC(ifNull(r.category_id, ''))));

CREATE VIEW stg_va_play_events AS
WITH extract(ifNull(toString(r.creator_id), ''), '[0-9]+') AS creator_digits,
     splitByChar('.', ifNull(r.app_ver, '')) AS version_parts
SELECT
    r.event_id                                                    AS play_id,
    lower(trim(ifNull(r.video_id, '')))                           AS video_id,
    if(creator_digits = '', '', concat('CR', leftPad(creator_digits, greatest(6, length(creator_digits)), '0'))) AS creator_id,
    fromUnixTimestamp64Milli(r.event_ts, 'UTC')                   AS event_at,
    toDate(event_at, 'Asia/Ho_Chi_Minh')                          AS event_date,
    ifNull(r.viewer_hash, '')                                     AS viewer_id,
    if(lower(trim(ifNull(r.surface, ''))) IN ('foryou', 'for_you'), 'FOR_YOU', upper(trim(ifNull(r.surface, '')))) AS surface_code,
    lower(trim(ifNull(r.device, '')))                             AS device_type,
    trim(ifNull(r.app_ver, ''))                                   AS app_version,
    toUInt32(toUInt32OrZero(version_parts[1]) * 10000 + toUInt32OrZero(version_parts[2]) * 100
             + toUInt32OrZero(version_parts[3]))                  AS app_version_num,
    upper(trim(ifNull(r.geo_country, '')))                        AS country_code,
    toUInt32(ifNull(r.watch_sec, 0) * 1000)                       AS watch_ms,
    toUInt32(ifNull(r.video_len_sec, 0) * 1000)                   AS video_duration_ms,
    if(video_duration_ms = 0, 0, least(watch_ms / video_duration_ms, 1)) AS completion_ratio,
    watch_ms >= 5000                                              AS is_qualified,
    ifNull(r.autoplay, 0) = 1                                     AS is_autoplay,
    r.event_id                                                    AS row_key,
    multiIf(r.event_ts IS NULL, 'BAD_DATE',
            video_id NOT IN (SELECT video_id FROM dim_video)
                OR creator_id NOT IN (SELECT creator_id FROM dim_creator), 'NO_CREATOR', '') AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_va_play_events) AS r;

CREATE VIEW stg_va_video_daily_stats AS
SELECT
    r.stat_date                                                   AS date,
    lower(trim(r.video_id))                                       AS video_id,
    toUInt64(ifNull(r.views_total, 0))                            AS views,
    toUInt64(ifNull(r.views_5s, 0))                               AS qualified_views,
    toDecimal64(ifNull(r.avg_watch_pct, 0), 4) / 100 * ifNull(r.views_total, 0) AS completion_sum,
    toUInt64(ifNull(r.watch_sec_total, 0) * 1000)                 AS watch_time,
    toUInt64(ifNull(r.likes, 0))                                  AS likes,
    toUInt64(ifNull(r.comments, 0))                               AS comments,
    toUInt64(ifNull(r.shares, 0))                                 AS shares,
    toDateTime64(r.updated_at, 3, 'UTC')                          AS source_updated_at,
    concat(r.video_id, '|', toString(r.stat_date))                AS row_key,
    if(video_id NOT IN (SELECT video_id FROM dim_video), 'NO_CREATOR', '') AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_va_video_daily_stats) AS r;

CREATE VIEW stg_cd_impression AS
SELECT
    r.impressionId                                                AS impression_id,
    ifNull(r.requestId, '')                                       AS request_id,
    lower(trim(ifNull(r.videoId, '')))                            AS video_id,
    ifNull(r.viewerId, '')                                        AS viewer_id,
    if(lower(trim(ifNull(r.surface, ''))) IN ('foryou', 'for_you'), 'FOR_YOU', upper(trim(ifNull(r.surface, '')))) AS surface_code,
    toTimeZone(toDateTime64(toString(r.servedAt), 3, 'Asia/Ho_Chi_Minh'), 'UTC') AS served_at,
    toDate(r.servedAt)                                            AS event_date,
    toUInt16(ifNull(r.slot, 0))                                   AS slot_position,
    ifNull(r.clicked, 0) = 1                                      AS is_clicked,
    toUInt32(ifNull(r.dwellMs, 0))                                AS dwell_ms,
    JSONExtractString(ifNull(r.model, ''), 'name')                AS model_name,
    JSONExtractString(ifNull(r.model, ''), 'version')             AS model_version,
    JSONExtractString(ifNull(r.exp, ''), 'bucket')                AS experiment_bucket,
    r.impressionId                                                AS row_key,
    multiIf(r.servedAt IS NULL, 'BAD_DATE',
            video_id NOT IN (SELECT video_id FROM dim_video), 'NO_CREATOR', '') AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_cd_impression) AS r;

CREATE VIEW stg_cd_impression_daily AS
SELECT
    toDate(r.statDate)                                            AS date,
    lower(trim(r.videoId))                                        AS video_id,
    toUInt64(ifNull(r.impressions, 0))                            AS impressions,
    toUInt64(ifNull(r.clicks, 0))                                 AS clicks,
    toTimeZone(toDateTime64(toString(r.updatedAt), 3, 'Asia/Ho_Chi_Minh'), 'UTC') AS source_updated_at,
    concat(r.videoId, '|', toString(r.statDate))                  AS row_key,
    if(video_id NOT IN (SELECT video_id FROM dim_video), 'NO_CREATOR', '') AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_cd_impression_daily) AS r;

CREATE VIEW stg_cd_capacity_forecast AS
SELECT
    toUInt32OrZero(replaceOne(trim(r.month), '-', ''))            AS month_key,
    if(lower(trim(r.surface)) IN ('foryou', 'for_you'), 'FOR_YOU', upper(trim(r.surface))) AS surface_code,
    toUInt64(ifNull(r.forecastImpr, 0))                           AS forecast_impressions,
    toTimeZone(toDateTime64(toString(r.createdAt), 3, 'Asia/Ho_Chi_Minh'), 'UTC') AS created_at,
    concat(r.month, '|', r.surface)                               AS row_key,
    if(match(trim(r.month), '^[0-9]{4}-(0[1-9]|1[0-2])$'), '', 'BAD_DATE') AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_cd_capacity_forecast) AS r;

CREATE VIEW stg_ts_audit_results AS
WITH extract(ifNull(r.CreatorRef, ''), '[0-9]+') AS creator_digits
SELECT
    toDate(parseDateTimeOrNull(toString(r.TrafficDate), '%Y%m%d')) AS traffic_date,
    if(creator_digits = '', '', concat('CR', leftPad(creator_digits, greatest(6, length(creator_digits)), '0'))) AS creator_id,
    toTimeZone(toDateTime64(toString(r.AuditedAtLocal), 3, 'Asia/Ho_Chi_Minh'), 'UTC') AS recorded_at,
    toUInt16(r.Revision)                                          AS revision,
    r.CaseId                                                      AS case_id,
    transform(upper(trim(ifNull(r.Verdict, ''))), ['OK', 'SUSPICIOUS', 'BANNED'], ['CLEAN', 'FLAGGED', 'SUSPENDED'], '') AS account_status,
    upper(trim(ifNull(r.Verdict, '')))                            AS source_verdict,
    toDecimal64(ifNull(r.IvtPct, 0), 6) / 100                     AS invalid_traffic_ratio,
    toUInt64(ifNull(r.FlaggedViews, 0))                           AS flagged_views,
    upper(trim(ifNull(r.Reason, '')))                             AS reason_code,
    trim(ifNull(r.Auditor, ''))                                   AS auditor_id,
    concat(r.CaseId, '|', toString(r.Revision))                   AS row_key,
    multiIf(traffic_date IS NULL OR recorded_at IS NULL, 'BAD_DATE', account_status = '', 'BAD_CODE',
            creator_id NOT IN (SELECT creator_id FROM dim_creator), 'NO_CREATOR', '') AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_ts_audit_results) AS r;

CREATE VIEW stg_fin_creator_payout AS
WITH extract(r.creator_code, '[0-9]+') AS creator_digits
SELECT
    toUInt32OrZero(replaceOne(trim(r.period), '-', ''))           AS month_key,
    toLastDayOfMonth(toDateOrNull(concat(trim(r.period), '-01'))) AS month_end,
    if(creator_digits = '', '', concat('CR', leftPad(creator_digits, greatest(6, length(creator_digits)), '0'))) AS creator_id,
    toDecimal64OrNull(trim(ifNull(r.gross_amount, '')), 0)        AS gross_payout_vnd,
    ifNull(toDecimal64OrNull(trim(ifNull(r.topup_amount, '')), 0), 0)      AS topup_vnd,
    ifNull(toDecimal64OrNull(trim(ifNull(r.adjustment_amount, '')), 0), 0) AS adjustment_vnd,
    ifNull(toDecimal64OrNull(trim(ifNull(r.pit_withheld, '')), 0), 0)      AS tax_withheld_vnd,
    toDecimal64OrNull(trim(ifNull(r.net_amount, '')), 0)          AS net_paid_vnd,
    toDate(parseDateTimeOrNull(trim(ifNull(r.payment_date, '')), '%d/%m/%Y')) AS payment_date,
    upper(trim(ifNull(r.payment_status, '')))                     AS payment_status,
    trim(ifNull(r.bank_ref, ''))                                  AS bank_ref,
    trim(ifNull(r.dss_run_ref, ''))                               AS dss_run_id,
    toTimeZone(toDateTime64(toString(r.updated_at), 3, 'Asia/Ho_Chi_Minh'), 'UTC') AS updated_at,
    concat(r.period, '|', r.creator_code)                         AS row_key,
    multiIf(NOT match(trim(r.period), '^[0-9]{4}-(0[1-9]|1[0-2])$'), 'BAD_DATE',
            trim(ifNull(r.payment_date, '')) != '' AND payment_date IS NULL, 'BAD_DATE',
            gross_payout_vnd IS NULL OR net_paid_vnd IS NULL, 'BAD_AMOUNT',
            creator_id NOT IN (SELECT creator_id FROM dim_creator), 'NO_CREATOR', '') AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_fin_creator_payout) AS r;

CREATE VIEW stg_fin_fund_budget AS
SELECT
    toUInt32OrZero(replaceOne(trim(r.period), '-', ''))           AS month_key,
    toDecimal64OrNull(trim(ifNull(r.fund_amount, '')), 0)         AS fund_vnd,
    toDecimal64OrNull(trim(ifNull(r.reserve_pct, '')), 6) / 100   AS reserve_ratio,
    trim(normalizeUTF8NFC(ifNull(r.approved_by, '')))             AS approved_by,
    toDate(parseDateTimeOrNull(trim(ifNull(r.approved_on, '')), '%d/%m/%Y')) AS approved_date,
    toTimeZone(toDateTime64(toString(r.updated_at), 3, 'Asia/Ho_Chi_Minh'), 'UTC') AS updated_at,
    r.period                                                      AS row_key,
    multiIf(NOT match(trim(r.period), '^[0-9]{4}-(0[1-9]|1[0-2])$'), 'BAD_DATE',
            fund_vnd IS NULL OR reserve_ratio IS NULL, 'BAD_AMOUNT', '') AS reject_rule,
    r.raw_row AS raw_row, r._batch_id AS _batch_id, r._ingested_at AS _ingested_at
FROM (SELECT *, formatRowNoNewline('JSONEachRow', * EXCEPT (_batch_id, _ingested_at)) AS raw_row
      FROM raw_fin_fund_budget) AS r;

-- CRM state of each creator in the latest copies: the creator row and its latest contract.
CREATE VIEW stg_crm_creator_state AS
SELECT
    c.creator_id AS creator_id, c.crm_internal_id AS crm_internal_id, c.handle AS handle, k.tier AS tier,
    k.contract_id AS contract_id, k.contract_type AS contract_type, k.contract_status AS contract_status,
    k.contract_start_date AS contract_start_date, k.contract_end_date AS contract_end_date,
    k.primary_category_id AS primary_category_id, c.joined_at AS joined_at, c.joined_date AS joined_date,
    c.province_code AS province_code, c.province_name AS province_name, c.country_code AS country_code,
    c.partner_manager AS partner_manager, c.payout_method AS payout_method, c.is_deleted AS is_deleted,
    greatest(c.updated_at, k.updated_at) AS source_changed_at,
    toDate(source_changed_at, 'Asia/Ho_Chi_Minh') AS change_date
FROM (SELECT * FROM stg_crm_creator
      WHERE reject_rule = '' AND _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_crm_creator)) AS c
LEFT JOIN (SELECT * FROM stg_crm_contract
           WHERE reject_rule = '' AND _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_crm_contract)
           ORDER BY contract_start_date DESC, updated_at DESC
           LIMIT 1 BY creator_id) AS k ON k.creator_id = c.creator_id
SETTINGS join_use_nulls = 0;

-- Creators whose CRM state differs from their current dim_creator version in a tracked attribute.
CREATE VIEW stg_crm_creator_change AS
SELECT s.*, d.creator_key AS current_key, d.valid_from AS current_from, d._version AS current_version
FROM stg_crm_creator_state AS s
INNER JOIN (SELECT * FROM dim_creator FINAL WHERE is_current) AS d ON d.creator_id = s.creator_id
WHERE (d.tier, d.contract_status, d.contract_id, d.contract_type, d.province_code, d.country_code,
       d.payout_method, d.is_deleted, d.primary_category_id)
   != (s.tier, s.contract_status, s.contract_id, s.contract_type, s.province_code, s.country_code,
       s.payout_method, s.is_deleted, s.primary_category_id);

-- Every stg row with its load status: feeds stg_rejected and the per-batch counts.
CREATE VIEW stg_row_status AS
SELECT 'video_catalog' AS source_table, row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_va_video_catalog
UNION ALL SELECT 'play_events', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_va_play_events
UNION ALL SELECT 'video_daily_stats', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_va_video_daily_stats
UNION ALL SELECT 'impression', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_cd_impression
UNION ALL SELECT 'impression_daily', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_cd_impression_daily
UNION ALL SELECT 'capacity_forecast', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_cd_capacity_forecast
UNION ALL SELECT 'AuditResults', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_ts_audit_results
UNION ALL SELECT 'creator', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_crm_creator
UNION ALL SELECT 'contract', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_crm_contract
UNION ALL SELECT 'creator_payout', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_fin_creator_payout
UNION ALL SELECT 'fund_budget', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_fin_fund_budget
UNION ALL SELECT 'category_mapping', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_ref_category_mapping
UNION ALL SELECT 'holiday_calendar', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_ref_holiday_calendar
UNION ALL SELECT 'province_mapping', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_ref_province_mapping
UNION ALL SELECT 'country_mapping', row_key, reject_rule, raw_row, _batch_id, _ingested_at FROM stg_ref_country_mapping;
