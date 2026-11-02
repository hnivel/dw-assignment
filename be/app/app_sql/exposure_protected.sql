-- Protected creators of the baseline run with their segment in the plan month, for the top-up forecast.
WITH
segment AS (
    SELECT creator_id,
           if(dateDiff('day', argMin(joined_date, valid_from), {month_start:Date}) < {tenure_days:UInt16},
              'NEW', argMin(tier, valid_from)) AS segment_code
    FROM dim_creator FINAL
    WHERE valid_from <= {month_end:Date} AND valid_to > {month_start:Date}
    GROUP BY creator_id
)
SELECT p.creator_id, g.segment_code, toFloat64(p.merit_vnd_exact) AS merit_vnd, toFloat64(p.payout_gross_vnd) AS payout_vnd
FROM dss_run_creator_payout AS p
INNER JOIN segment AS g ON g.creator_id = p.creator_id
WHERE p.run_id = {run_id:String} AND p.tier_at_start = 'T1' AND p.payout_gross_vnd > 0;
