-- creator_category_month.sql: rebuild one month of fact_creator_category_daily and swap it in as one piece.
-- Parameters: batch_id (String), month (UInt32, yyyymm)

DROP TABLE IF EXISTS tmp_fact_creator_category_daily;

CREATE TABLE tmp_fact_creator_category_daily AS fact_creator_category_daily;

-- The month's video days summed per creator version, category and day.
INSERT INTO tmp_fact_creator_category_daily
SELECT creator_key, category_id, date, sum(views), sum(qualified_views), sum(watch_time), sum(impressions),
       sum(likes), sum(shares), sum(completion_sum), countIf(views > 0), sum(clicks), sum(comments),
       {batch_id:String}, now64(3), toUnixTimestamp64Milli(now64(3))
FROM fact_video_daily FINAL
WHERE toYYYYMM(date) = {month:UInt32}
GROUP BY creator_key, category_id, date;

ALTER TABLE fact_creator_category_daily REPLACE PARTITION {month:UInt32} FROM tmp_fact_creator_category_daily;

DROP TABLE tmp_fact_creator_category_daily;
