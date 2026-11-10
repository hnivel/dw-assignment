-- facts.sql: daily video facts, events and audits from the stg rows of this batch and the retried rejects.
-- Every fact points to the dim_creator version valid on its day (ASOF join on valid_from).
-- Parameters: batch_id (String)

-- Each (video, day) touched in this batch, rebuilt from its latest S1 daily stats and latest S2 daily impressions.
INSERT INTO fact_video_daily
WITH
touched AS (
    SELECT video_id, date FROM stg_va_video_daily_stats
    WHERE reject_rule = ''
      AND (_batch_id = {batch_id:String}
           OR row_key IN (SELECT row_key FROM stg_rejected FINAL WHERE source_table = 'video_daily_stats' AND NOT resolved))
    UNION DISTINCT
    SELECT video_id, date FROM stg_cd_impression_daily
    WHERE reject_rule = ''
      AND (_batch_id = {batch_id:String}
           OR row_key IN (SELECT row_key FROM stg_rejected FINAL WHERE source_table = 'impression_daily' AND NOT resolved))
),
s1 AS (
    SELECT video_id, date, views, qualified_views, completion_sum, watch_time, likes, comments, shares,
           source_updated_at AS s1_updated_at
    FROM stg_va_video_daily_stats
    WHERE reject_rule = '' AND (video_id, date) IN touched
    ORDER BY s1_updated_at DESC
    LIMIT 1 BY video_id, date
),
s2 AS (
    SELECT video_id, date, impressions, clicks, ifNull(source_updated_at, toDateTime64(0, 3, 'UTC')) AS s2_updated_at
    FROM stg_cd_impression_daily
    WHERE reject_rule = '' AND (video_id, date) IN touched
    ORDER BY s2_updated_at DESC
    LIMIT 1 BY video_id, date
)
SELECT d.date, d.video_id, k.creator_key, v.category_id, d.views, d.qualified_views, d.completion_sum, d.watch_time,
       d.impressions, d.clicks, d.likes, d.comments, d.shares, d.updated_at,
       {batch_id:String}, now64(3), toUnixTimestamp64Milli(d.updated_at)
FROM (SELECT video_id, date, views, qualified_views, completion_sum, watch_time, impressions, clicks, likes, comments,
             shares, greatest(s1_updated_at, s2_updated_at) AS updated_at
      FROM s1 FULL JOIN s2 USING (video_id, date)) AS d
INNER JOIN (SELECT video_id, creator_id, category_id FROM dim_video FINAL) AS v ON v.video_id = d.video_id
ASOF LEFT JOIN (SELECT creator_id, valid_from, creator_key FROM dim_creator FINAL) AS k
    ON k.creator_id = v.creator_id AND d.date >= k.valid_from
SETTINGS join_use_nulls = 0;

-- Plays; the creator is the one on the event, the category comes from the video.
INSERT INTO fact_play_event
SELECT p.event_date, p.event_at, p.play_id, p.video_id, k.creator_key, v.category_id, p.viewer_id, p.surface_code,
       p.device_type, p.app_version, p.app_version_num, p.country_code, p.watch_ms, p.video_duration_ms,
       p.completion_ratio, p.is_qualified, p.is_autoplay, {batch_id:String}, now64(3)
FROM (SELECT * FROM stg_va_play_events
      WHERE reject_rule = ''
        AND (_batch_id = {batch_id:String}
             OR row_key IN (SELECT row_key FROM stg_rejected FINAL WHERE source_table = 'play_events' AND NOT resolved))) AS p
INNER JOIN (SELECT video_id, category_id FROM dim_video FINAL) AS v ON v.video_id = p.video_id
ASOF LEFT JOIN (SELECT creator_id, valid_from, creator_key FROM dim_creator FINAL) AS k
    ON k.creator_id = p.creator_id AND p.event_date >= k.valid_from
SETTINGS join_use_nulls = 0;

-- Impressions; S2 has no creator id, so the creator comes from the video.
INSERT INTO fact_impression_event
SELECT i.event_date, i.served_at, i.impression_id, i.request_id, i.video_id, k.creator_key, v.category_id,
       i.viewer_id, i.surface_code, i.slot_position, i.is_clicked, i.dwell_ms, i.model_name, i.model_version,
       i.experiment_bucket, {batch_id:String}, now64(3)
FROM (SELECT * FROM stg_cd_impression
      WHERE reject_rule = ''
        AND (_batch_id = {batch_id:String}
             OR row_key IN (SELECT row_key FROM stg_rejected FINAL WHERE source_table = 'impression' AND NOT resolved))) AS i
INNER JOIN (SELECT video_id, creator_id, category_id FROM dim_video FINAL) AS v ON v.video_id = i.video_id
ASOF LEFT JOIN (SELECT creator_id, valid_from, creator_key FROM dim_creator FINAL) AS k
    ON k.creator_id = v.creator_id AND i.event_date >= k.valid_from
SETTINGS join_use_nulls = 0;

-- Audits; every revision is kept.
INSERT INTO fact_fraud_audit_version
SELECT a.traffic_date, k.creator_key, a.recorded_at, a.revision, a.case_id, a.account_status, a.source_verdict,
       a.invalid_traffic_ratio, a.flagged_views, a.reason_code, a.auditor_id, {batch_id:String}, now64(3)
FROM (SELECT * FROM stg_ts_audit_results
      WHERE reject_rule = ''
        AND (_batch_id = {batch_id:String}
             OR row_key IN (SELECT row_key FROM stg_rejected FINAL WHERE source_table = 'AuditResults' AND NOT resolved))) AS a
ASOF LEFT JOIN (SELECT creator_id, valid_from, creator_key FROM dim_creator FINAL) AS k
    ON k.creator_id = a.creator_id AND a.traffic_date >= k.valid_from
SETTINGS join_use_nulls = 0;
