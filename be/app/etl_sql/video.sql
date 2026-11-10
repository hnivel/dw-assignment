-- video.sql: dim_video and the creator ids seen in the sources (map_creator_identity). Runs after dim_creator.
-- Parameters: batch_id (String)

-- Catalog rows of this batch and retried rows whose creator is now known.
INSERT INTO dim_video
SELECT video_id, creator_id, title, raw_category_code, category_id, is_category_fallback, duration_ms, language_code,
       published_at, published_date, video_status, is_monetizable, removed_at,
       {batch_id:String}, now64(3), source_updated_ms
FROM stg_va_video_catalog
WHERE reject_rule = ''
  AND (_batch_id = {batch_id:String}
       OR row_key IN (SELECT row_key FROM stg_rejected FINAL WHERE source_table = 'video_catalog' AND NOT resolved));

-- Every creator id copied in this batch, with its standard id when the creator is in dim_creator.
INSERT INTO map_creator_identity
WITH extract(ids.source_key, '[0-9]+') AS digits,
     if(digits = '', '', concat('CR', leftPad(digits, greatest(6, length(digits)), '0'))) AS standard_id
SELECT ids.source_system, ids.source_key,
       if(standard_id IN (SELECT creator_id FROM dim_creator), standard_id, ''),
       standard_id IN (SELECT creator_id FROM dim_creator),
       ifNull(seen.first_seen_at, now64(3)), now64(3), toUnixTimestamp64Milli(now64(3))
FROM (
    SELECT 'VIDEO_ANALYTICS' AS source_system, toString(owner_id) AS source_key
    FROM raw_va_video_catalog WHERE _batch_id = {batch_id:String} AND owner_id IS NOT NULL
    UNION DISTINCT
    SELECT 'VIDEO_ANALYTICS', toString(creator_id) FROM raw_va_play_events
    WHERE _batch_id = {batch_id:String} AND creator_id IS NOT NULL
    UNION DISTINCT
    SELECT 'TRUST_SAFETY', CreatorRef FROM raw_ts_audit_results
    WHERE _batch_id = {batch_id:String} AND CreatorRef IS NOT NULL
    UNION DISTINCT
    SELECT 'CRM', toString(id) FROM raw_crm_creator WHERE _batch_id = {batch_id:String}
    UNION DISTINCT
    SELECT 'CRM', creator_code FROM raw_crm_creator WHERE _batch_id = {batch_id:String} AND creator_code IS NOT NULL
    UNION DISTINCT
    SELECT 'FINANCE', creator_code FROM raw_fin_creator_payout WHERE _batch_id = {batch_id:String}
) AS ids
LEFT JOIN (SELECT source_system, source_key, first_seen_at FROM map_creator_identity FINAL) AS seen
    ON seen.source_system = ids.source_system AND seen.source_key = ids.source_key
SETTINGS join_use_nulls = 1;
