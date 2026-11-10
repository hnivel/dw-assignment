-- reference.sql: category mapping and the calendar (dim_date, dim_month) from the latest reference copy.
-- Parameters: batch_id (String)

-- Category mappings copied in this batch.
INSERT INTO map_category
SELECT source_system, raw_code, category_id, valid_from, valid_to, note,
       {batch_id:String}, now64(3), toUnixTimestamp64Milli(now64(3))
FROM stg_ref_category_mapping
WHERE _batch_id = {batch_id:String} AND reject_rule = '';

DROP TABLE IF EXISTS tmp_dim_date;

CREATE TABLE tmp_dim_date AS dim_date;

-- Every day of 2024 to 2027 with its holiday, Tết flag (Tết Nguyên Đán days) and season index (1 when no calendar row).
INSERT INTO tmp_dim_date
SELECT days.day, toYYYYMMDD(days.day), toDayOfMonth(days.day), toDayOfWeek(days.day), toYYYYMM(days.day),
       toStartOfMonth(days.day), toQuarter(days.day), toYear(days.day), toDayOfWeek(days.day) >= 6,
       ifNull(h.is_day_off, false), ifNull(h.holiday_name, ''), ifNull(positionCaseInsensitiveUTF8(h.holiday_name, 'nguyên đán') > 0, false),
       ifNull(h.season_index, toDecimal32(1, 2))
FROM (SELECT toDate('2024-01-01') + number AS day FROM numbers(1461)) AS days
LEFT JOIN (SELECT * FROM stg_ref_holiday_calendar WHERE reject_rule = '') AS h ON h.date = days.day
SETTINGS join_use_nulls = 1;

-- Swap the rebuilt calendar in as one piece.
EXCHANGE TABLES dim_date AND tmp_dim_date;

DROP TABLE tmp_dim_date;

DROP TABLE IF EXISTS tmp_dim_month;

CREATE TABLE tmp_dim_month AS dim_month;

-- One row per month of dim_date.
INSERT INTO tmp_dim_month
SELECT month, min(date), max(date), count(), any(quarter), any(year), max(is_tet_period)
FROM dim_date
GROUP BY month;

EXCHANGE TABLES dim_month AND tmp_dim_month;

DROP TABLE tmp_dim_month;
