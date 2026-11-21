-- Protected creators of the base month's approved run with their segment at the plan month start (latest version
-- starting on or before it, as known now), merit and pay, and the mean payout of the last three months (the base
-- month's run and the two Finance months before it), the base of the floor, for the top-up forecast.
-- Parameters: run_id (String), month_start (Date, first day of the plan month).
WITH
segment AS (
    SELECT creator_id, argMax(segment, valid_from) AS segment_code
    FROM dim_creator FINAL
    WHERE valid_from <= {month_start:Date}
    GROUP BY creator_id
),
payouts AS (
    SELECT creator_id, toFloat64(payout_gross_vnd) AS pay
    FROM dss_run_creator_payout
    WHERE run_id = {run_id:String}
    UNION ALL
    SELECT c.creator_id, toFloat64(sum(f.gross_payout_vnd))
    FROM fact_finance_payout_month AS f
    INNER JOIN dim_creator AS c FINAL USING (creator_key)
    WHERE f.month_key IN (toYYYYMM(addMonths({month_start:Date}, -2)), toYYYYMM(addMonths({month_start:Date}, -3)))
    GROUP BY c.creator_id, f.month_key
),
mean_payout AS (
    SELECT creator_id, avg(pay) AS avg3_payout_vnd
    FROM payouts
    GROUP BY creator_id
)
SELECT p.creator_id, g.segment_code, toFloat64(p.merit_vnd_exact) AS merit_vnd, toFloat64(p.payout_gross_vnd) AS payout_vnd,
       a.avg3_payout_vnd
FROM dss_run_creator_payout AS p
INNER JOIN segment AS g ON g.creator_id = p.creator_id
INNER JOIN mean_payout AS a ON a.creator_id = p.creator_id
WHERE p.run_id = {run_id:String} AND p.is_protected;
