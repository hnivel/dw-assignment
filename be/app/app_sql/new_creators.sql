-- Number of creators in the NEW segment at the start of the plan month (latest version starting on or before it, as
-- known now), N_NEW of the derived minimum share s_new = d_min x N_NEW / T.
-- Parameters: month_start (Date, first day of the plan month).
SELECT count() AS new_creators
FROM (
    SELECT creator_id, argMax(segment, valid_from) AS segment_code
    FROM dim_creator FINAL
    WHERE valid_from <= {month_start:Date}
    GROUP BY creator_id
)
WHERE segment_code = 'NEW';
