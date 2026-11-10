-- S4 Creator CRM (MySQL, database creator_crm). Rows are overwritten in place.

CREATE TABLE creator (
    id             INT PRIMARY KEY,         -- e.g. 123
    creator_code   VARCHAR(16),             -- CR000123
    handle         VARCHAR(64),
    display_name   VARCHAR(128),
    gender         VARCHAR(8),              -- M, Nam, F, Nữ
    birth_date     DATE,                    -- 1900-01-01 means unknown
    province       VARCHAR(64),             -- free text
    country        VARCHAR(64),             -- free text
    joined_at      DATETIME,
    manager_email  VARCHAR(128),
    payout_method  VARCHAR(16),
    updated_at     DATETIME NOT NULL,
    is_deleted     TINYINT(1) NOT NULL DEFAULT 0
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX idx_creator_updated_at ON creator (updated_at);

CREATE TABLE contract (
    contract_id       VARCHAR(32) PRIMARY KEY,
    creator_id        INT,
    tier_name         VARCHAR(16),          -- Gold, Silver, Bronze
    contract_type     VARCHAR(16),
    status            VARCHAR(16),          -- ACTIVE, PAUSED, ENDED
    start_date        DATE,
    end_date          DATE NULL,
    primary_category  VARCHAR(32),
    updated_at        DATETIME NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX idx_contract_updated_at ON contract (updated_at);
