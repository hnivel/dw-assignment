-- creator_graduation.sql: a creator is NEW for 90 days after joining; split each current NEW version on that day.
-- Runs before and after creator_scd2.sql: a creator whose pending CRM change is dated on or before the graduation
-- day is skipped in the first run and split in the second, once the change is applied.
-- Parameters: batch_id (String), as_of_date (Date, Vietnam day of as_of)

-- Open the graduated version (segment = tier) on joined_date + 90.
INSERT INTO dim_creator
SELECT * REPLACE (
    (SELECT max(creator_key) FROM dim_creator) + row_number() OVER (ORDER BY creator_id) AS creator_key,
    tier AS segment, joined_date + 90 AS valid_from, toDate('2100-01-01') AS valid_to,
    {batch_id:String} AS _batch_id, now64(3) AS _ingested_at, 1 AS _version)
FROM (SELECT * FROM dim_creator FINAL
      WHERE is_current AND segment = 'NEW' AND joined_date + 90 <= {as_of_date:Date}
        AND creator_id NOT IN (SELECT creator_id FROM stg_crm_creator_change WHERE change_date <= joined_date + 90));

-- Close the NEW version on the same day.
INSERT INTO dim_creator
SELECT * REPLACE (
    joined_date + 90 AS valid_to, false AS is_current,
    {batch_id:String} AS _batch_id, now64(3) AS _ingested_at, _version + 1 AS _version)
FROM (SELECT * FROM dim_creator FINAL
      WHERE is_current AND segment = 'NEW' AND joined_date + 90 <= {as_of_date:Date}
        AND creator_id NOT IN (SELECT creator_id FROM stg_crm_creator_change WHERE change_date <= joined_date + 90));

-- Merge the versions so that readers without FINAL see one row per creator_key.
OPTIMIZE TABLE dim_creator FINAL;
