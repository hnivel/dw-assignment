-- rejects.sql: keep stg_rejected in step with what loaded. Runs after every core load of the batch.
-- Parameters: batch_id (String)

-- Resolve earlier rejects whose row loads now: the same raw row retried, or a newer copy of a full-read row.
INSERT INTO stg_rejected
SELECT j.source_table, j.row_key, j.rule_id, j.reason, j.raw_row, true, j._batch_id, j._ingested_at, j._version + 1
FROM (SELECT * FROM stg_rejected FINAL WHERE NOT resolved) AS j
INNER JOIN (SELECT source_table, row_key, max(_ingested_at) AS loaded_copy_at
            FROM stg_row_status
            WHERE reject_rule = ''
              AND (source_table, row_key) IN (SELECT source_table, row_key FROM stg_rejected FINAL WHERE NOT resolved)
            GROUP BY source_table, row_key) AS c
    ON c.source_table = j.source_table AND c.row_key = j.row_key
WHERE c.loaded_copy_at >= j._ingested_at;

-- Set aside the rows of this batch that cannot load, with the reason.
INSERT INTO stg_rejected
SELECT source_table, row_key, reject_rule,
       transform(reject_rule, ['NO_CREATOR', 'BAD_DATE', 'BAD_CODE', 'BAD_AMOUNT'],
                 ['video or creator not in core yet; retried on the next run', 'date or time missing or not parsable',
                  'code not in the reference list', 'amount missing or not parsable'], reject_rule),
       raw_row, false, _batch_id, _ingested_at, toUnixTimestamp64Milli(now64(3))
FROM stg_row_status
WHERE _batch_id = {batch_id:String} AND reject_rule != '';
