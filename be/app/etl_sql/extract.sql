-- extract.sql: copy the sources into raw, only rows whose time is at or before as_of.
-- Large tables: rows of the 60-day look-back window not copied yet, so rows written late for past days still arrive
-- (the video catalog has no look-back limit).
-- Small tables: a full copy, skipped when it is identical to the last copy.
-- Parameters: batch_id (String), as_of (DateTime64(3)), lookback_from (DateTime64(3))

-- S1 video catalog: new or updated catalog rows of any age; facts of a video never copied could not load.
INSERT INTO raw_va_video_catalog
SELECT *, {batch_id:String}, now64(3) FROM src_video_analytics.video_catalog
WHERE updated_ts <= toUnixTimestamp64Milli({as_of:DateTime64(3)})
  AND (video_id, updated_ts) NOT IN (SELECT video_id, updated_ts FROM raw_va_video_catalog);

-- S1 play events: new events (duplicated event ids are copied as they are).
INSERT INTO raw_va_play_events
SELECT *, {batch_id:String}, now64(3) FROM src_video_analytics.play_events
WHERE event_ts > toUnixTimestamp64Milli({lookback_from:DateTime64(3)})
  AND event_ts <= toUnixTimestamp64Milli({as_of:DateTime64(3)})
  AND (event_id, event_ts) NOT IN (SELECT event_id, event_ts FROM raw_va_play_events
                                   WHERE event_ts > toUnixTimestamp64Milli({lookback_from:DateTime64(3)}));

-- S1 daily stats: new or updated (video, day) rows.
INSERT INTO raw_va_video_daily_stats
SELECT *, {batch_id:String}, now64(3) FROM src_video_analytics.video_daily_stats
WHERE updated_at > {lookback_from:DateTime64(3)} AND updated_at <= {as_of:DateTime64(3)}
  AND (video_id, stat_date, updated_at) NOT IN (SELECT video_id, stat_date, updated_at FROM raw_va_video_daily_stats
                                                WHERE updated_at > {lookback_from:DateTime64(3)});

-- S2 impressions: new impressions (servedAt is Vietnam time).
INSERT INTO raw_cd_impression
SELECT *, {batch_id:String}, now64(3) FROM src_content_distribution.impression
WHERE toDateTime(toString(servedAt), 'Asia/Ho_Chi_Minh') > {lookback_from:DateTime64(3)}
  AND toDateTime(toString(servedAt), 'Asia/Ho_Chi_Minh') <= {as_of:DateTime64(3)}
  AND (impressionId, servedAt) NOT IN (SELECT impressionId, servedAt FROM raw_cd_impression
                                       WHERE toDateTime(toString(servedAt), 'Asia/Ho_Chi_Minh') > {lookback_from:DateTime64(3)});

-- S2 daily impressions: new or updated (video, day) rows (updatedAt is Vietnam time).
INSERT INTO raw_cd_impression_daily
SELECT *, {batch_id:String}, now64(3) FROM src_content_distribution.impression_daily
WHERE toDateTime(toString(updatedAt), 'Asia/Ho_Chi_Minh') > {lookback_from:DateTime64(3)}
  AND toDateTime(toString(updatedAt), 'Asia/Ho_Chi_Minh') <= {as_of:DateTime64(3)}
  AND (statDate, videoId, updatedAt) NOT IN (SELECT statDate, videoId, updatedAt FROM raw_cd_impression_daily
                                             WHERE toDateTime(toString(updatedAt), 'Asia/Ho_Chi_Minh') > {lookback_from:DateTime64(3)});

-- S3 audits: new audits and revisions (AuditedAtLocal is Vietnam time).
INSERT INTO raw_ts_audit_results
SELECT *, {batch_id:String}, now64(3) FROM src_trust_safety.AuditResults
WHERE toDateTime64(toString(AuditedAtLocal), 6, 'Asia/Ho_Chi_Minh') > {lookback_from:DateTime64(3)}
  AND toDateTime64(toString(AuditedAtLocal), 6, 'Asia/Ho_Chi_Minh') <= {as_of:DateTime64(3)}
  AND (CaseId, Revision, AuditedAtLocal) NOT IN (SELECT CaseId, Revision, AuditedAtLocal FROM raw_ts_audit_results
                                                 WHERE toDateTime64(toString(AuditedAtLocal), 6, 'Asia/Ho_Chi_Minh') > {lookback_from:DateTime64(3)});

-- S2 capacity forecasts: full copy of the forecasts created by as_of.
INSERT INTO raw_cd_capacity_forecast
WITH src AS (SELECT * FROM src_content_distribution.capacity_forecast
             WHERE toDateTime(toString(createdAt), 'Asia/Ho_Chi_Minh') <= {as_of:DateTime64(3)})
SELECT *, {batch_id:String}, now64(3) FROM src
WHERE (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', *))) FROM src)
   != (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', * EXCEPT (_batch_id, _ingested_at)))) FROM raw_cd_capacity_forecast
       WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_cd_capacity_forecast));

-- S4 creators: full copy of the rows updated by as_of.
INSERT INTO raw_crm_creator
WITH src AS (SELECT * FROM src_creator_crm.creator
             WHERE toDateTime(toString(updated_at), 'Asia/Ho_Chi_Minh') <= {as_of:DateTime64(3)})
SELECT *, {batch_id:String}, now64(3) FROM src
WHERE (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', *))) FROM src)
   != (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', * EXCEPT (_batch_id, _ingested_at)))) FROM raw_crm_creator
       WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_crm_creator));

-- S4 contracts: full copy of the rows updated by as_of.
INSERT INTO raw_crm_contract
WITH src AS (SELECT * FROM src_creator_crm.contract
             WHERE toDateTime(toString(updated_at), 'Asia/Ho_Chi_Minh') <= {as_of:DateTime64(3)})
SELECT *, {batch_id:String}, now64(3) FROM src
WHERE (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', *))) FROM src)
   != (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', * EXCEPT (_batch_id, _ingested_at)))) FROM raw_crm_contract
       WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_crm_contract));

-- S5 payouts: full copy of the rows updated by as_of.
INSERT INTO raw_fin_creator_payout
WITH src AS (SELECT * FROM src_finance.creator_payout
             WHERE toDateTime(toString(updated_at), 'Asia/Ho_Chi_Minh') <= {as_of:DateTime64(3)})
SELECT *, {batch_id:String}, now64(3) FROM src
WHERE (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', *))) FROM src)
   != (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', * EXCEPT (_batch_id, _ingested_at)))) FROM raw_fin_creator_payout
       WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_fin_creator_payout));

-- S5 fund budgets: full copy of the rows updated by as_of.
INSERT INTO raw_fin_fund_budget
WITH src AS (SELECT * FROM src_finance.fund_budget
             WHERE toDateTime(toString(updated_at), 'Asia/Ho_Chi_Minh') <= {as_of:DateTime64(3)})
SELECT *, {batch_id:String}, now64(3) FROM src
WHERE (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', *))) FROM src)
   != (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', * EXCEPT (_batch_id, _ingested_at)))) FROM raw_fin_fund_budget
       WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_fin_fund_budget));

-- S6 category mapping: full copy.
INSERT INTO raw_ref_category_mapping
WITH src AS (SELECT * FROM src_reference.category_mapping)
SELECT *, {batch_id:String}, now64(3) FROM src
WHERE (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', *))) FROM src)
   != (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', * EXCEPT (_batch_id, _ingested_at)))) FROM raw_ref_category_mapping
       WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_ref_category_mapping));

-- S6 holiday calendar: full copy.
INSERT INTO raw_ref_holiday_calendar
WITH src AS (SELECT * FROM src_reference.holiday_calendar)
SELECT *, {batch_id:String}, now64(3) FROM src
WHERE (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', *))) FROM src)
   != (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', * EXCEPT (_batch_id, _ingested_at)))) FROM raw_ref_holiday_calendar
       WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_ref_holiday_calendar));

-- S6 province mapping: full copy.
INSERT INTO raw_ref_province_mapping
WITH src AS (SELECT * FROM src_reference.province_mapping)
SELECT *, {batch_id:String}, now64(3) FROM src
WHERE (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', *))) FROM src)
   != (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', * EXCEPT (_batch_id, _ingested_at)))) FROM raw_ref_province_mapping
       WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_ref_province_mapping));

-- S6 country mapping: full copy.
INSERT INTO raw_ref_country_mapping
WITH src AS (SELECT * FROM src_reference.country_mapping)
SELECT *, {batch_id:String}, now64(3) FROM src
WHERE (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', *))) FROM src)
   != (SELECT count(), sum(cityHash64(formatRowNoNewline('TSV', * EXCEPT (_batch_id, _ingested_at)))) FROM raw_ref_country_mapping
       WHERE _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_ref_country_mapping));
