-- S5 Finance (MySQL, database finance). Legacy.

CREATE TABLE creator_payout (
    period             VARCHAR(7),          -- 2026-09
    creator_code       VARCHAR(16),
    gross_amount       DECIMAL(18,0),
    topup_amount       DECIMAL(18,0),
    adjustment_amount  DECIMAL(18,0),
    pit_withheld       DECIMAL(18,0),
    net_amount         DECIMAL(18,0),
    payment_date       VARCHAR(10),         -- text dd/MM/yyyy
    payment_status     VARCHAR(16),
    bank_ref           VARCHAR(64),
    dss_run_ref        VARCHAR(32),
    updated_at         DATETIME NOT NULL,
    PRIMARY KEY (period, creator_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- A correction overwrites the whole month.

CREATE TABLE fund_budget (
    period         VARCHAR(7) PRIMARY KEY,
    fund_amount    DECIMAL(18,0),
    reserve_pct    DECIMAL(5,2),            -- 4 means 4%
    approved_by    VARCHAR(64),
    approved_on    VARCHAR(10),             -- text dd/MM/yyyy
    updated_at     DATETIME NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
