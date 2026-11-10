-- Stand-in for the payout solver: a run built from a snapshot's marts with fixed rates (EDU apart) and one
-- engagement bonus for everyone; protected creators topped up to their floor.
-- Parameters: run_id (String), snapshot_id (String), month_key (UInt32), rpm_vnd, edu_rpm_vnd, bonus (Float64)

INSERT INTO dss_run_category_rpm
SELECT {run_id:String}, k.category_id, if(k.category_id = 'EDU', {edu_rpm_vnd:Float64}, {rpm_vnd:Float64}) AS rpm, 10000, sum(toFloat64(m.net_qviews_k)) * (1 + {bonus:Float64}),
       sum(toFloat64(m.net_qviews_k)) * (1 + {bonus:Float64}) * rpm, countIf(m.creator_id != '')
FROM dim_category AS k FINAL
LEFT JOIN mart_creator_category_month AS m FINAL
    ON m.category_code = k.category_id AND m.snapshot_id = {snapshot_id:String}
GROUP BY k.category_id;

INSERT INTO dss_run_creator_category
SELECT {run_id:String}, m.creator_id, m.category_code, {bonus:Float64}, toFloat64(m.net_qviews_k) * (1 + {bonus:Float64}),
       toFloat64(m.net_qviews_k) * (1 + {bonus:Float64}) * toFloat64(r.rpm_vnd)
FROM mart_creator_category_month AS m FINAL
INNER JOIN dss_run_category_rpm AS r ON r.category_code = m.category_code AND r.run_id = {run_id:String}
WHERE m.snapshot_id = {snapshot_id:String};

INSERT INTO dss_run_creator_payout
SELECT {run_id:String}, {month_key:UInt32}, m.creator_id, m.tier_at_start, m.dominant_category_code,
       is_eligible, is_protected, if(is_protected, floor_vnd, NULL),
       merit, topup, round(merit + topup + toFloat64(m.audit_adjustment_vnd)), m.audit_adjustment_vnd, 0,
       round(merit + topup + toFloat64(m.audit_adjustment_vnd)), 0, m.payout_prev_vnd,
       if(ifNull(m.payout_prev_vnd, 0) > 0, (merit + topup) / toFloat64(m.payout_prev_vnd) - 1, NULL),
       if(topup > 0, 'FLOOR_T1', '')
FROM
(
    SELECT m.*,
           m.contract_status_at_start = 'ACTIVE' AND NOT m.is_suspended                      AS is_eligible,
           is_eligible AND m.tier_at_start = 'T1' AND m.videos_published >= 8
                       AND ifNull(m.payout_prev_vnd, 0) > 0                                  AS is_protected,
           ceil(0.9 * toFloat64(ifNull(m.payout_prev_vnd, 0)))                               AS floor_vnd,
           if(is_eligible, toFloat64(ifNull(c.merit, 0)), 0)                                 AS merit,
           if(is_protected, greatest(floor_vnd - merit, 0), 0)                               AS topup
    FROM mart_creator_month AS m FINAL
    LEFT JOIN
    (
        SELECT creator_id, sum(merit_vnd_exact) AS merit
        FROM dss_run_creator_category
        WHERE run_id = {run_id:String}
        GROUP BY creator_id
    ) AS c ON c.creator_id = m.creator_id
    WHERE m.snapshot_id = {snapshot_id:String}
) AS m;
