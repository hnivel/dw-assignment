-- Application database: Creator Resource Allocation DSS (PostgreSQL)
-- Companion to dw-schema.md section 6. Records people create, change and approve.

CREATE TABLE app_user (
    user_id       TEXT PRIMARY KEY,
    display_name  TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('ANALYST', 'HEAD_OF_ECOSYSTEM', 'FINANCE_CONTROLLER'))
);

CREATE TABLE input_snapshot (
    snapshot_id      TEXT PRIMARY KEY,                 -- SNAP-202609-01
    month_key        INT NOT NULL,                     -- yyyymm
    audit_as_of      TIMESTAMPTZ NOT NULL,             -- tau
    dq_passed        BOOLEAN,                          -- NULL = checks not run yet
    dq_report        JSONB,
    created_by       TEXT NOT NULL REFERENCES app_user,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE payout_policy (                          -- immutable versions
    policy_id           TEXT NOT NULL,
    version             INT  NOT NULL,
    month_key           INT  NOT NULL,
    name                TEXT NOT NULL DEFAULT '',
    fund_vnd            NUMERIC(18,0) NOT NULL CHECK (fund_vnd > 0),                    -- B
    reserve_ratio       NUMERIC(9,6)  NOT NULL CHECK (reserve_ratio BETWEEN 0 AND 1),   -- rho
    distributable_vnd   NUMERIC(18,0) GENERATED ALWAYS AS (ROUND(fund_vnd * (1 - reserve_ratio))) STORED,
    floor_ratio         NUMERIC(9,6)  NOT NULL CHECK (floor_ratio BETWEEN 0 AND 1),     -- phi
    min_videos          INT           NOT NULL CHECK (min_videos >= 0),                 -- n_min
    edu_multiplier      NUMERIC(9,6)  NOT NULL CHECK (edu_multiplier >= 0),             -- mu
    rpm_min_vnd         NUMERIC(18,4) NOT NULL CHECK (rpm_min_vnd >= 0),                -- r_min
    bonus_max_ratio     NUMERIC(9,6)  NOT NULL CHECK (bonus_max_ratio BETWEEN 0 AND 1), -- beta_max
    cr_low_ratio        NUMERIC(9,6)  NOT NULL,                                         -- CR_0
    cr_high_ratio       NUMERIC(9,6)  NOT NULL,                                         -- CR_1
    topup_tolerance     NUMERIC(9,6)  NOT NULL DEFAULT 0.01,                            -- epsilon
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
    solve_time_ms           INT,
    status                  TEXT NOT NULL DEFAULT 'DRAFT'
                            CHECK (status IN ('DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED')),
    created_by              TEXT NOT NULL REFERENCES app_user,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_by              TEXT REFERENCES app_user,
    decided_at              TIMESTAMPTZ,
    FOREIGN KEY (policy_id, policy_version) REFERENCES payout_policy,
    CHECK (decided_by IS NULL OR decided_by <> created_by)
);
CREATE UNIQUE INDEX one_approved_payout_run_per_month ON payout_run (month_key) WHERE status = 'APPROVED';

CREATE TABLE exposure_plan (
    plan_id                 TEXT PRIMARY KEY,         -- EXP-202609-02
    month_key               INT  NOT NULL,
    baseline_month_key      INT  NOT NULL,
    s_new                   NUMERIC(9,6) NOT NULL CHECK (s_new BETWEEN 0 AND 1),
    tenure_threshold_days   INT  NOT NULL CHECK (tenure_threshold_days > 0),
    psi                     NUMERIC(9,6) NOT NULL CHECK (psi BETWEEN 0 AND 1),
    lambda_max              NUMERIC(9,6) NOT NULL CHECK (lambda_max >= 1),
    total_impressions_k     NUMERIC(18,3),
    s_new_max               NUMERIC(9,6),
    distributable_vnd       NUMERIC(18,0) NOT NULL,
    solver_status           TEXT NOT NULL CHECK (solver_status IN ('OPTIMAL', 'INFEASIBLE')),
    objective_watch_hours   NUMERIC(18,3),
    solve_time_ms           INT,
    status                  TEXT NOT NULL DEFAULT 'DRAFT'
                            CHECK (status IN ('DRAFT', 'SUBMITTED', 'APPROVED', 'REJECTED')),
    created_by              TEXT NOT NULL REFERENCES app_user,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_by              TEXT REFERENCES app_user,
    decided_at              TIMESTAMPTZ,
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
