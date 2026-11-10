-- S6 Reference (PostgreSQL, database reference). Maintained by hand.

CREATE TABLE category_mapping (
    source_system  TEXT,
    raw_code       TEXT,
    std_category   TEXT,
    valid_from     DATE,
    valid_to       DATE,
    note           TEXT
);

CREATE TABLE holiday_calendar (
    date          DATE PRIMARY KEY,
    holiday_name  TEXT,
    is_day_off    BOOLEAN,
    season_index  NUMERIC(4,2)
);

CREATE TABLE province_mapping (
    raw_name       TEXT,
    province_code  TEXT,
    province_name  TEXT
);

CREATE TABLE country_mapping (
    raw_name      TEXT,
    country_code  TEXT,
    country_name  TEXT
);
