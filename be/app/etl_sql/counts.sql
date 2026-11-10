-- counts.sql: rows per source table and layer for this batch (raw = core + rejected when nothing is lost).
-- Parameters: batch_id (String), as_of (DateTime64(3))

-- raw: rows copied; rejected: rows set aside; core: rows that loaded.
INSERT INTO etl_batch_count (batch_id, as_of, layer, table_name, row_count)
SELECT {batch_id:String}, {as_of:DateTime64(3)}, layer, table_name, row_count
FROM (
    SELECT 'raw' AS layer, 'video_catalog' AS table_name, count() AS row_count FROM raw_va_video_catalog WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'play_events', count() FROM raw_va_play_events WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'video_daily_stats', count() FROM raw_va_video_daily_stats WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'impression', count() FROM raw_cd_impression WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'impression_daily', count() FROM raw_cd_impression_daily WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'capacity_forecast', count() FROM raw_cd_capacity_forecast WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'AuditResults', count() FROM raw_ts_audit_results WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'creator', count() FROM raw_crm_creator WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'contract', count() FROM raw_crm_contract WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'creator_payout', count() FROM raw_fin_creator_payout WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'fund_budget', count() FROM raw_fin_fund_budget WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'category_mapping', count() FROM raw_ref_category_mapping WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'holiday_calendar', count() FROM raw_ref_holiday_calendar WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'province_mapping', count() FROM raw_ref_province_mapping WHERE _batch_id = {batch_id:String}
    UNION ALL SELECT 'raw', 'country_mapping', count() FROM raw_ref_country_mapping WHERE _batch_id = {batch_id:String}
    UNION ALL
    SELECT 'rejected', source_table, count() FROM stg_rejected FINAL
    WHERE _batch_id = {batch_id:String} AND NOT resolved GROUP BY source_table
    UNION ALL
    SELECT 'core', source_table, count() FROM stg_row_status
    WHERE _batch_id = {batch_id:String} AND reject_rule = '' GROUP BY source_table
);
