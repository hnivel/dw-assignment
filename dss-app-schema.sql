-- Application database: Creator Resource Allocation DSS (PostgreSQL)
-- Companion to dw-schema.md section 6. Records people create, change and approve.

CREATE TABLE app_user (
    user_id       TEXT PRIMARY KEY,
    display_name  TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('ANALYST', 'APPROVER', 'FINANCE'))
);

CREATE TABLE dq_rule_set (                            -- business limits of gate checks 3, 4, 5; immutable versions
    version                INT PRIMARY KEY,
    unmapped_max_share     NUMERIC(9,6) NOT NULL CHECK (unmapped_max_share BETWEEN 0 AND 1),     -- DQ_UNMAPPED
    reserve_max_ratio      NUMERIC(9,6) NOT NULL CHECK (reserve_max_ratio BETWEEN 0 AND 1),      -- DQ_BUDGET
    fund_change_max_ratio  NUMERIC(9,6) NOT NULL CHECK (fund_change_max_ratio >= 0),             -- DQ_BUDGET
    pending_max_share      NUMERIC(9,6) NOT NULL CHECK (pending_max_share BETWEEN 0 AND 1),      -- DQ_PENDING
    created_by             TEXT NOT NULL REFERENCES app_user,
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE input_snapshot (
    snapshot_id      TEXT PRIMARY KEY,                 -- SNAP-202609-01
    month_key        INT NOT NULL,                     -- yyyymm
    audit_as_of      TIMESTAMPTZ NOT NULL,             -- tau
    dq_passed        BOOLEAN,                          -- NULL = checks not run yet
    dq_report        JSONB,
    dq_rule_version  INT REFERENCES dq_rule_set,       -- business limits used by the gate
    created_by       TEXT NOT NULL REFERENCES app_user,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE policy (                                 -- Pay and Plan settings; immutable versions
    policy_id           TEXT NOT NULL,
    version             INT  NOT NULL,
    month_key           INT  NOT NULL,
    name                TEXT NOT NULL DEFAULT '',
    fund_vnd            NUMERIC(18,0) NOT NULL CHECK (fund_vnd > 0),                    -- fund
    reserve_ratio       NUMERIC(9,6)  NOT NULL CHECK (reserve_ratio BETWEEN 0 AND 1),   -- rho
    distributable_vnd   NUMERIC(18,0) GENERATED ALWAYS AS (ROUND(fund_vnd * (1 - reserve_ratio))) STORED,  -- B
    floor_ratio         NUMERIC(9,6)  NOT NULL CHECK (floor_ratio BETWEEN 0 AND 1),     -- F_i = floor_ratio x last pay
    min_videos          INT           NOT NULL CHECK (min_videos >= 0),                 -- n_min
    category_rules      JSONB         NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(category_rules) = 'array'),  -- r_category >= ratio r_reference
    rpm_min_vnd         NUMERIC(18,4) NOT NULL CHECK (rpm_min_vnd >= 0),                -- r_min
    bonus_max_ratio     NUMERIC(9,6)  NOT NULL CHECK (bonus_max_ratio BETWEEN 0 AND 1), -- beta_max
    cr_low_ratio        NUMERIC(9,6)  NOT NULL,                                         -- CR_0
    cr_high_ratio       NUMERIC(9,6)  NOT NULL,                                         -- CR_1
    topup_tolerance     NUMERIC(9,6)  NOT NULL DEFAULT 0.01 CHECK (topup_tolerance BETWEEN 0 AND 1),  -- epsilon
    psi_t1              NUMERIC(9,6)  NOT NULL CHECK (psi_t1 BETWEEN 0 AND 1),        -- lower band x_T1 >= psi L_T1
    psi_t2              NUMERIC(9,6)  NOT NULL CHECK (psi_t2 BETWEEN 0 AND 1),        -- lower band x_T2 >= psi L_T2
    psi_t3              NUMERIC(9,6)  NOT NULL CHECK (psi_t3 BETWEEN 0 AND 1),        -- lower band x_T3 >= psi L_T3
    upper_band_t1       NUMERIC(9,6)  NOT NULL CHECK (upper_band_t1 >= 1),           -- upper band x_T1 <= u L_T1
    upper_band_t2       NUMERIC(9,6)  NOT NULL CHECK (upper_band_t2 >= 1),           -- upper band x_T2 <= u L_T2
    upper_band_t3       NUMERIC(9,6)  NOT NULL CHECK (upper_band_t3 >= 1),           -- upper band x_T3 <= u L_T3
    min_share_t1        NUMERIC(9,6)  NOT NULL DEFAULT 0 CHECK (min_share_t1 BETWEEN 0 AND 1),  -- x_T1 >= sigma T
    min_share_t2        NUMERIC(9,6)  NOT NULL DEFAULT 0 CHECK (min_share_t2 BETWEEN 0 AND 1),  -- x_T2 >= sigma T
    min_share_t3        NUMERIC(9,6)  NOT NULL DEFAULT 0 CHECK (min_share_t3 BETWEEN 0 AND 1),  -- x_T3 >= sigma T
    d_min               NUMERIC(18,0) NOT NULL CHECK (d_min >= 0),                       -- impressions per NEW creator
    created_by          TEXT NOT NULL REFERENCES app_user,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (policy_id, version),
    CHECK (0 <= cr_low_ratio AND cr_low_ratio < cr_high_ratio AND cr_high_ratio <= 1)
);

CREATE TABLE payout_run (
    run_id                  TEXT PRIMARY KEY,         -- RUN-202609-003
    snapshot_id             TEXT NOT NULL REFERENCES input_snapshot,
    month_key               INT  NOT NULL,
    policy_id               TEXT NOT NULL,
    policy_version          INT  NOT NULL,
    scenario                TEXT NOT NULL CHECK (scenario IN ('B1_KEEP_RPM', 'B2_UNIFORM', 'DSS_LP')),
    solver_status           TEXT NOT NULL CHECK (solver_status IN ('OPTIMAL', 'INFEASIBLE', 'NOT_APPLICABLE')),
    stage1_topup_vnd        NUMERIC(24,6),
    stage2_max_rpm_change   NUMERIC(9,6),
    adjustment_total_vnd    NUMERIC(18,0),            -- sum of a_i inside the budget
    budget_vnd              NUMERIC(18,0) NOT NULL,   -- B_t = fund x (1 - rho) + reserve carried in
    reserve_in_vnd          NUMERIC(18,0) NOT NULL,   -- reserve held back from last month's fund
    solve_time_ms           INT,
    status                  TEXT NOT NULL DEFAULT 'DRAFT'
                            CHECK (status IN ('DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED', 'PAID')),
    created_by              TEXT NOT NULL REFERENCES app_user,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_by              TEXT REFERENCES app_user,
    decided_at              TIMESTAMPTZ,
    paid_by                 TEXT REFERENCES app_user,
    paid_at                 TIMESTAMPTZ,
    FOREIGN KEY (policy_id, policy_version) REFERENCES policy,
    CHECK (decided_by IS NULL OR decided_by <> created_by),
    CHECK ((status = 'PAID') = (paid_by IS NOT NULL))
);
CREATE UNIQUE INDEX one_approved_payout_run_per_month ON payout_run (month_key) WHERE status IN ('APPROVED', 'PAID');

CREATE TABLE exposure_plan (
    plan_id                 TEXT PRIMARY KEY,         -- EXP-202609-02
    month_key               INT  NOT NULL,
    baseline_month_key      INT  NOT NULL,
    policy_id               TEXT NOT NULL,
    policy_version          INT  NOT NULL,
    s_new                   NUMERIC(9,6) NOT NULL CHECK (s_new >= 0),   -- d_min x N_NEW / T
    new_creators            INT NOT NULL,             -- N_NEW at month start
    total_impressions_m     NUMERIC(18,6) NOT NULL CHECK (total_impressions_m > 0),   -- T
    s_new_max               NUMERIC(9,6),
    distributable_vnd       NUMERIC(18,0) NOT NULL,   -- B_t = fund x (1 - rho) + reserve carried in
    reserve_in_vnd          NUMERIC(18,0) NOT NULL,   -- reserve held back from last month's fund
    solver_status           TEXT NOT NULL CHECK (solver_status IN ('OPTIMAL', 'INFEASIBLE')),
    watch_time_s            NUMERIC(24,3),            -- sum of w_s x_s
    forecast_topup_vnd      NUMERIC(18,0),
    solve_time_ms           INT,
    status                  TEXT NOT NULL DEFAULT 'DRAFT'
                            CHECK (status IN ('DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED')),
    created_by              TEXT NOT NULL REFERENCES app_user,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_by              TEXT REFERENCES app_user,
    decided_at              TIMESTAMPTZ,
    FOREIGN KEY (policy_id, policy_version) REFERENCES policy,
    CHECK (decided_by IS NULL OR decided_by <> created_by)
);
CREATE UNIQUE INDEX one_approved_exposure_plan_per_month ON exposure_plan (month_key) WHERE status = 'APPROVED';

CREATE TABLE decision_log (
    log_id        BIGSERIAL PRIMARY KEY,
    object_type   TEXT NOT NULL CHECK (object_type IN ('PAYOUT_RUN', 'EXPOSURE_PLAN')),
    object_id     TEXT NOT NULL,
    from_status   TEXT NOT NULL,
    to_status     TEXT NOT NULL,
    user_id       TEXT NOT NULL REFERENCES app_user,
    comment       TEXT NOT NULL DEFAULT '',
    changed_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX decision_log_object ON decision_log (object_type, object_id);

CREATE TABLE month_simulation (                       -- what the recommender served in a simulated month
    month_key   INT PRIMARY KEY,                      -- yyyymm
    summary     JSONB NOT NULL,                       -- organic and served impressions and views per segment
    created_by  TEXT NOT NULL REFERENCES app_user,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
