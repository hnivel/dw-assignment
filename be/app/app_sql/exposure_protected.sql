-- Protected creators of the base month's approved run with their segment at the plan month start (latest version
-- starting on or before it, as known now), merit and pay, for the top-up forecast.
-- Parameters: run_id (String), month_start (Date, first day of the plan month).
WITH
segment AS (
    SELECT creator_id, argMax(segment, valid_from) AS segment_code
    FROM dim_creator FINAL
    WHERE valid_from <= {month_start:Date}
    GROUP BY creator_id
)
SELECT p.creator_id, g.segment_code, toFloat64(p.merit_vnd_exact) AS merit_vnd, toFloat64(p.payout_gross_vnd) AS payout_vnd
FROM dss_run_creator_payout AS p
INNER JOIN segment AS g ON g.creator_id = p.creator_id
WHERE p.run_id = {run_id:String} AND p.is_protected;
