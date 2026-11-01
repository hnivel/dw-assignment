-- Data warehouse DDL: Creator Resource Allocation DSS
-- Companion to dw-schema.md

-- Raw tables copy source tables column by column, with the source types.
-- Two examples; the other raw_* tables follow the same pattern.

CREATE TABLE raw_ts_audit_results
(
    CaseId          String,
    CreatorRef      String,
    TrafficDate     Int32,                          -- 20260901
    Verdict         String,
    IvtPct          Decimal(5,2),                   -- percent
    FlaggedViews    Int64,
    Reason          Nullable(String),
    Revision        Int16,
    AuditedAtLocal  DateTime64(3),                  -- source TIMESTAMP without zone, Vietnam time
    Auditor         String,
    _source_table   LowCardinality(String),
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(_ingested_at)
ORDER BY (CreatorRef, TrafficDate, Revision, _ingested_at);

CREATE TABLE raw_cd_impression
(
    impressionId    String,
    requestId       String,
    videoId         String,
    viewerId        String,
    surface         String,
    slot            Int32,
    servedAt        DateTime64(3),                  -- source DATETIME, Vietnam time
    clicked         UInt8,
    dwellMs         Int64,
    model           String,                         -- source JSON column
    exp             String,                         -- source JSON column
    _source_table   LowCardinality(String),
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(_ingested_at)
ORDER BY (videoId, servedAt, impressionId)
TTL toDateTime(_ingested_at) + INTERVAL 13 MONTH;

CREATE TABLE stg_rejected
(
    source_table    LowCardinality(String),
    rule_id         LowCardinality(String),
    reason          String,
    raw_row         String,
    _batch_id       String,
    _ingested_at    DateTime64(3, 'UTC') DEFAULT now64(3)
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(_ingested_at)
ORDER BY (source_table, rule_id, _ingested_at);

CREATE TABLE dim_date
(
    date            Date,
    date_key        UInt32,                         -- yyyymmdd
    day_of_month    UInt8,
    day_of_week     UInt8,                          -- 1 = Monday
    day_name        LowCardinality(String),
    iso_week        UInt8,
    month_key       UInt32,
    month_start     Date,
    quarter         UInt8,
    year            UInt16,
    is_weekend      Bool,
    is_holiday      Bool,
    holiday_name    String,
    is_tet_period   Bool,
    season_index    Decimal(6,3)                    -- 1.000 = normal day
)
ENGINE = MergeTree
ORDER BY date;

CREATE TABLE dim_month
(
    month_key       UInt32,
    month_start     Date,
    month_end       Date,
    days_in_month   UInt8,
    quarter         UInt8,
    year            UInt16,
    is_tet_month    Bool,
    close_date      Date,
    views_frozen_at Nullable(DateTime64(3, 'UTC')), -- watermark for the payout snapshot
    _version        UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY month_key;

CREATE TABLE dim_category
(
    category_code    LowCardinality(String),        -- EDU, TECH, MUSIC, ENT, GENERAL
    category_name_vi String,
    category_name_en String,
    is_strategic     Bool,                          -- EDU
    is_fallback      Bool,                          -- GENERAL
    display_order    UInt8,
    description      String,
    _version         UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY category_code;

CREATE TABLE map_category
(
    source_system     LowCardinality(String),       -- VIDEO_ANALYTICS, CRM
    raw_category_code String,
    category_code     LowCardinality(String),
    valid_from        Date,
    valid_to          Date DEFAULT toDate('2100-01-01'),
    note              String,
    _batch_id         String,
    _ingested_at      DateTime64(3, 'UTC'),
    _version          UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY (source_system, raw_category_code, valid_from);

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

CREATE TABLE dim_creator                            -- SCD type 2
(
    creator_id            String,
    valid_from            Date,
    valid_to              Date DEFAULT toDate('2100-01-01'),  -- exclusive
    is_current            Bool,
    crm_internal_id       UInt64,
    handle                String,
    country_code          LowCardinality(String),
    province_code         LowCardinality(String),
    joined_at             DateTime64(3, 'UTC'),
    joined_date           Date,
    tier                  LowCardinality(String),   -- T1, T2, T3
    tier_since            Nullable(Date),
    contract_id           String,
    contract_type         LowCardinality(String),
    contract_status       LowCardinality(String),   -- ACTIVE, PAUSED, TERMINATED
    contract_start_date   Nullable(Date),
    contract_end_date     Nullable(Date),
    primary_category_code LowCardinality(String),
    partner_manager       String,
    payout_method         LowCardinality(String),   -- BANK, EWALLET
    payout_provider       LowCardinality(String),
    is_deleted            Bool,
    source_changed_at     DateTime64(3, 'UTC'),
    _batch_id             String,
    _ingested_at          DateTime64(3, 'UTC'),
    _version              UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY (creator_id, valid_from);

CREATE TABLE dim_creator_pii                        -- personal data, restricted access
(
    creator_id            String,
    display_name          String,
    gender                LowCardinality(String),   -- MALE, FEMALE, OTHER, UNKNOWN
    birth_year            Nullable(UInt16),
    _batch_id             String,
    _ingested_at          DateTime64(3, 'UTC'),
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
    category_code         LowCardinality(String),
    is_category_fallback  Bool,
    duration_ms           UInt32,
    language_code         LowCardinality(String),
    published_at          DateTime64(3, 'UTC'),
    published_date        Date,
    video_status          LowCardinality(String),   -- PUBLIC, PRIVATE, REMOVED
    is_monetizable        Bool,
    removed_at            Nullable(DateTime64(3, 'UTC')),
    first_seen_at         DateTime64(3, 'UTC'),
    _batch_id             String,
    _ingested_at          DateTime64(3, 'UTC'),
    _version              UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY (creator_id, video_id);

CREATE TABLE dim_viewer
(
    viewer_id             String,
    first_seen_date       Date,
    last_seen_date        Date,
    country_code          LowCardinality(String),
    primary_device        LowCardinality(String),
    _version              UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY viewer_id;

CREATE TABLE dim_surface
(
    surface_code    LowCardinality(String),         -- FOR_YOU, SEARCH, PROFILE, EXPLORE
    surface_name    String,
    is_feed         Bool,
    _version        UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY surface_code;

CREATE TABLE dim_segment
(
    segment_code    LowCardinality(String),         -- NEW, T1, T2, T3
    segment_name    String,
    rule_text       String,
    display_order   UInt8,
    _version        UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY segment_code;

CREATE TABLE dim_audit_status
(
    status_code     LowCardinality(String),         -- CLEAN, FLAGGED, SUSPENDED, PENDING
    is_payable      Bool,
    description     String,
    _version        UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY status_code;

CREATE TABLE fact_play_event
(
    event_date          Date,                       -- ICT
    event_at            DateTime64(3, 'UTC'),
    play_id             String,
    video_id            String,
    creator_id          String,
    category_code       LowCardinality(String),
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
    _ingested_at        DateTime64(3, 'UTC')
)
ENGINE = ReplacingMergeTree(_ingested_at)
PARTITION BY toYYYYMM(event_date)
ORDER BY (creator_id, event_date, video_id, play_id)
TTL event_date + INTERVAL 25 MONTH;

CREATE TABLE fact_impression_event
(
    event_date          Date,
    served_at           DateTime64(3, 'UTC'),
    impression_id       String,
    request_id          String,
    video_id            String,
    creator_id          String,
    category_code       LowCardinality(String),
    viewer_id           String,
    surface_code        LowCardinality(String),
    slot_position       UInt16,
    is_clicked          Bool,
    dwell_ms            UInt32,
    model_name          LowCardinality(String),
    model_version       LowCardinality(String),
    experiment_bucket   LowCardinality(String),
    _batch_id           String,
    _ingested_at        DateTime64(3, 'UTC')
)
ENGINE = ReplacingMergeTree(_ingested_at)
PARTITION BY toYYYYMM(event_date)
ORDER BY (creator_id, event_date, video_id, impression_id)
TTL event_date + INTERVAL 25 MONTH;

CREATE TABLE fact_video_daily
(
    date                     Date,
    video_id                 String,
    creator_id               String,
    category_code            LowCardinality(String),
    raw_views                UInt64,
    qualified_views          UInt64,
    completion_weighted_sum  Decimal(20,4),         -- sum of completion ratio x raw views
    watch_ms                 UInt64,
    qualified_watch_ms       UInt64,
    unique_viewers           UInt64,                -- not additive across days
    impressions              UInt64,
    clicks                   UInt64,
    likes                    UInt64,
    comments                 UInt64,
    shares                   UInt64,
    saves                    UInt64,
    new_followers            UInt64,
    source_updated_at        DateTime64(3, 'UTC'),
    _batch_id                String,
    _ingested_at             DateTime64(3, 'UTC'),
    _version                 UInt64
)
ENGINE = ReplacingMergeTree(_version)
PARTITION BY toYYYYMM(date)
ORDER BY (creator_id, date, video_id);

CREATE TABLE fact_creator_category_daily
(
    date                     Date,
    creator_id               String,
    category_code            LowCardinality(String),
    videos_with_views        UInt32,
    raw_views                UInt64,
    qualified_views          UInt64,                -- G
    completion_weighted_sum  Decimal(20,4),
    watch_ms                 UInt64,
    qualified_watch_ms       UInt64,
    impressions              UInt64,
    clicks                   UInt64,
    likes                    UInt64,
    comments                 UInt64,
    shares                   UInt64,
    saves                    UInt64,
    new_followers            UInt64,
    _batch_id                String,
    _ingested_at             DateTime64(3, 'UTC'),
    _version                 UInt64
)
ENGINE = ReplacingMergeTree(_version)
PARTITION BY toYYYYMM(date)
ORDER BY (creator_id, date, category_code);

CREATE TABLE fact_fraud_audit_version                -- every revision kept
(
    traffic_date            Date,
    creator_id              String,
    recorded_at             DateTime64(3, 'UTC'),
    revision                UInt16,
    case_id                 String,
    account_status          LowCardinality(String),  -- CLEAN, FLAGGED, SUSPENDED
    source_verdict          LowCardinality(String),  -- OK, SUSPICIOUS, BANNED
    invalid_traffic_ratio   Decimal(9,6),
    flagged_views           UInt64,
    reason_code             LowCardinality(String),
    auditor_id              LowCardinality(String),
    _batch_id               String,
    _ingested_at            DateTime64(3, 'UTC')
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(traffic_date)
ORDER BY (creator_id, traffic_date, recorded_at, revision);

CREATE TABLE fact_account_action
(
    creator_id          String,
    action              LowCardinality(String),     -- SUSPEND, REINSTATE, WARN
    effective_from      DateTime64(3, 'UTC'),
    effective_to        Nullable(DateTime64(3, 'UTC')),
    case_id             String,
    _batch_id           String,
    _ingested_at        DateTime64(3, 'UTC')
)
ENGINE = MergeTree
ORDER BY (creator_id, effective_from);

CREATE TABLE fact_finance_payout_month
(
    month_key           UInt32,
    creator_id          String,
    gross_payout_vnd    Decimal(18,0),
    topup_vnd           Decimal(18,0),
    adjustment_vnd      Decimal(18,0),
    tax_withheld_vnd    Decimal(18,0),
    net_paid_vnd        Decimal(18,0),
    payment_date        Nullable(Date),
    payment_status      LowCardinality(String),     -- PAID, FAILED, ON_HOLD
    bank_ref            String,
    dss_run_id          String,
    _batch_id           String,
    _ingested_at        DateTime64(3, 'UTC'),
    _version            UInt64
)
ENGINE = ReplacingMergeTree(_version)
PARTITION BY month_key
ORDER BY (month_key, creator_id);

CREATE TABLE fact_fund_budget_month
(
    month_key           UInt32,
    fund_vnd            Decimal(18,0),
    reserve_ratio       Decimal(9,6),
    approved_by         String,
    approved_date       Date,
    _batch_id           String,
    _ingested_at        DateTime64(3, 'UTC'),
    _version            UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY month_key;

CREATE TABLE fact_exposure_delivered_daily
(
    date                    Date,
    segment_code            LowCardinality(String),
    plan_id                 String,
    planned_impressions     UInt64,
    delivered_impressions   UInt64,
    _batch_id               String,
    _ingested_at            DateTime64(3, 'UTC'),
    _version                UInt64
)
ENGINE = ReplacingMergeTree(_version)
PARTITION BY toYYYYMM(date)
ORDER BY (date, segment_code);

CREATE TABLE fact_capacity_forecast_month
(
    month_key               UInt32,
    surface_code            LowCardinality(String),
    forecast_impressions    UInt64,
    _version                UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY (month_key, surface_code);

CREATE TABLE fact_audit_capacity_month
(
    month_key               UInt32,
    capacity_creator_days   UInt32,
    _version                UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY month_key;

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
    qualified_watch_ms       UInt64,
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
    contract_status_at_start LowCardinality(String),
    joined_date              Date,
    tenure_days_at_start     UInt16,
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
    qualified_watch_ms       UInt64,
    payout_prev_vnd          Nullable(Decimal(18,0)),  -- NULL = no payout last month
    topup_prev_vnd           Nullable(Decimal(18,0)),
    carry_in_vnd             Decimal(18,0),
    _version                 UInt64
)
ENGINE = ReplacingMergeTree(_version)
PARTITION BY month_key
ORDER BY (snapshot_id, creator_id);

CREATE TABLE mart_segment_month
(
    month_key                UInt32,
    tenure_threshold_days    UInt16,                -- segment depends on this parameter
    segment_code             LowCardinality(String),
    creators                 UInt32,
    impressions              UInt64,
    qualified_watch_ms       UInt64,
    merit_vnd                Decimal(18,0),         -- at the month's approved RPM
    impressions_k            Decimal(18,3) MATERIALIZED impressions / 1000,
    watch_hours_per_k_impr   Decimal(18,6) MATERIALIZED if(impressions = 0, 0, qualified_watch_ms / 3600000 / (impressions / 1000)),
    payout_vnd_per_k_impr    Decimal(18,6) MATERIALIZED if(impressions = 0, 0, toFloat64(merit_vnd) / (impressions / 1000)),
    _version                 UInt64
)
ENGINE = ReplacingMergeTree(_version)
ORDER BY (month_key, tenure_threshold_days, segment_code);

CREATE TABLE mart_dq_result
(
    check_date      Date,
    checked_at      DateTime64(3, 'UTC'),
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

CREATE TABLE dss_input_snapshot
(
    snapshot_id         String,                     -- SNAP-202609-01
    month_key           UInt32,
    audit_as_of         DateTime64(3, 'UTC'),       -- tau
    views_frozen_at     DateTime64(3, 'UTC'),
    dq_passed           Bool,
    dq_report           String,                     -- JSON
    created_by          String,
    created_at          DateTime64(3, 'UTC')
)
ENGINE = MergeTree
ORDER BY (month_key, snapshot_id);

CREATE TABLE dss_payout_policy                      -- immutable versions
(
    policy_id           String,
    version             UInt16,
    month_key           UInt32,
    policy_name         String,
    fund_vnd            Decimal(18,0),              -- B
    reserve_ratio       Decimal(9,6),               -- rho
    distributable_vnd   Decimal(18,0),              -- B_d
    floor_ratio         Decimal(9,6),               -- phi
    min_videos          UInt16,                     -- n_min
    edu_multiplier      Decimal(9,6),               -- mu
    rpm_min_vnd         Decimal(18,4),              -- r_min
    bonus_max_ratio     Decimal(9,6),               -- beta_max
    cr_low_ratio        Decimal(9,6),               -- CR_0
    cr_high_ratio       Decimal(9,6),               -- CR_1
    topup_tolerance     Decimal(9,6),               -- epsilon
    merit_share_target  Decimal(9,6),
    created_by          String,
    created_at          DateTime64(3, 'UTC'),
    note                String
)
ENGINE = MergeTree
ORDER BY (policy_id, version);

CREATE TABLE dss_exposure_plan                      -- one row per solved plan
(
    plan_id                 String,                 -- EXP-202609-02
    month_key               UInt32,
    baseline_month_key      UInt32,
    s_new                   Decimal(9,6),
    tenure_threshold_days   UInt16,
    psi                     Decimal(9,6),
    lambda_max              Decimal(9,6),
    total_impressions_k     Decimal(18,3),          -- I
    s_new_max               Decimal(9,6),
    distributable_vnd       Decimal(18,0),
    solver_name             LowCardinality(String),
    solver_status           LowCardinality(String), -- OPTIMAL, INFEASIBLE
    objective_watch_hours   Decimal(18,3),
    solve_time_ms           UInt32,
    created_by              String,
    created_at              DateTime64(3, 'UTC'),
    note                    String
)
ENGINE = MergeTree
ORDER BY (month_key, plan_id);

CREATE TABLE dss_exposure_plan_segment
(
    plan_id                  String,
    segment_code             LowCardinality(String),
    baseline_impressions_k   Decimal(18,3),         -- x0_g
    watch_hours_per_k_impr   Decimal(18,6),         -- w_g
    payout_vnd_per_k_impr    Decimal(18,6),         -- p_g
    planned_impressions_k    Decimal(18,3),         -- x_g
    multiplier               Decimal(9,6),          -- x_g / x0_g
    is_at_lower_band         Bool,
    is_at_upper_band         Bool,
    forecast_watch_hours     Decimal(18,3),
    forecast_merit_vnd       Decimal(18,0),
    forecast_topup_vnd       Decimal(18,0),
    income_change_ratio      Decimal(9,6)
)
ENGINE = MergeTree
ORDER BY (plan_id, segment_code);

CREATE TABLE dss_payout_run
(
    run_id                  String,                 -- RUN-202609-003
    snapshot_id             String,
    month_key               UInt32,
    policy_id               String,
    policy_version          UInt16,
    scenario                LowCardinality(String), -- B1_KEEP_RPM, B2_UNIFORM, DSS_LP
    solver_name             LowCardinality(String),
    solver_status           LowCardinality(String), -- OPTIMAL, INFEASIBLE, NOT_APPLICABLE
    stage1_topup_vnd        Decimal(24,6),
    stage2_max_rpm_change   Decimal(9,6),
    binding_constraints     Array(String),
    solve_time_ms           UInt32,
    created_by              String,
    created_at              DateTime64(3, 'UTC')
)
ENGINE = MergeTree
ORDER BY (month_key, run_id);

CREATE TABLE dss_decision_status_event
(
    object_type     LowCardinality(String),         -- PAYOUT_RUN, EXPOSURE_PLAN
    object_id       String,
    month_key       UInt32,
    status          LowCardinality(String),         -- DRAFT, SUBMITTED, APPROVED, REJECTED, SUPERSEDED
    changed_by      String,
    changed_at      DateTime64(3, 'UTC'),
    comment         String
)
ENGINE = MergeTree
ORDER BY (object_type, month_key, object_id, changed_at);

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
    payout_gross_vnd        Decimal(18,0),
    audit_adjustment_vnd    Decimal(18,0),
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

-- Example: audit state as of tau
SELECT
    creator_id,
    traffic_date,
    argMax(account_status, (recorded_at, revision))        AS account_status,
    argMax(invalid_traffic_ratio, (recorded_at, revision)) AS invalid_traffic_ratio
FROM fact_fraud_audit_version
WHERE traffic_date BETWEEN {month_start:Date} AND {month_end:Date}
  AND recorded_at <= {tau:DateTime64(3)}
GROUP BY creator_id, traffic_date;

-- Example: segment baseline (Q12)
WITH creator_segment AS
(
    SELECT
        creator_id,
        if(dateDiff('day', joined_date, {month_start:Date}) < {tenure_days:UInt16}, 'NEW', tier) AS segment_code
    FROM dim_creator FINAL
    WHERE valid_from <= {month_start:Date} AND valid_to > {month_start:Date}
)
SELECT
    s.segment_code,
    uniqExact(d.creator_id)     AS creators,
    sum(d.impressions)          AS impressions,
    sum(d.qualified_watch_ms)   AS qualified_watch_ms
FROM fact_creator_category_daily AS d FINAL
INNER JOIN creator_segment AS s ON s.creator_id = d.creator_id
WHERE d.date BETWEEN {month_start:Date} AND {month_end:Date}
GROUP BY s.segment_code;
