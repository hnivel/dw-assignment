-- Stand-in for the solver: a September payout run built from the marts with RPM 9,000 in every category,
-- protected creators topped up to their floor. Lets Q4 to Q15 run on realistic shapes.

INSERT INTO dss_payout_run VALUES
    ('RUN-202609-001', 'SNAP-202609-01', 202609, 'POL-2026-09', 1, 'DSS_LP', 'stub', 'OPTIMAL', 0, 0, [], 5, 'analyst', now64(3));

INSERT INTO dss_run_category_rpm
SELECT 'RUN-202609-001', c.category_code, if(c.category_code = 'EDU', 10800, 9000), 10000,
       sum(m.net_qviews_k), sum(m.net_qviews_k) * if(c.category_code = 'EDU', 10800, 9000), uniqExact(m.creator_id)
FROM dim_category AS c
LEFT JOIN mart_creator_category_month AS m FINAL
    ON m.category_code = c.category_code AND m.snapshot_id = 'SNAP-202609-01'
GROUP BY c.category_code;

INSERT INTO dss_run_creator_category
SELECT 'RUN-202609-001', m.creator_id, m.category_code, 0, m.net_qviews_k, m.net_qviews_k * r.rpm_vnd
FROM mart_creator_category_month AS m FINAL
INNER JOIN dss_run_category_rpm AS r ON r.category_code = m.category_code AND r.run_id = 'RUN-202609-001'
WHERE m.snapshot_id = 'SNAP-202609-01';

INSERT INTO dss_run_creator_payout
SELECT 'RUN-202609-001', 202609, m.creator_id, m.tier_at_start, m.dominant_category_code,
       is_eligible, is_protected, if(is_protected, floor_vnd, NULL),
       merit, topup, round(merit + topup), 0, 0, round(merit + topup), 0,
       m.payout_prev_vnd,
       if(ifNull(m.payout_prev_vnd, 0) > 0, (merit + topup) / toFloat64(m.payout_prev_vnd) - 1, NULL),
       if(topup > 0, 'FLOOR_T1', '')
FROM
(
    SELECT m.*,
           toFloat64(ifNull(c.merit, 0))                                                     AS merit_raw,
           m.contract_status_at_start = 'ACTIVE' AND NOT m.is_suspended                      AS is_eligible,
           is_eligible AND m.tier_at_start = 'T1' AND m.videos_published >= 8
                       AND ifNull(m.payout_prev_vnd, 0) > 0                                  AS is_protected,
           ceil(0.9 * toFloat64(ifNull(m.payout_prev_vnd, 0)))                               AS floor_vnd,
           if(is_eligible, merit_raw, 0)                                                     AS merit,
           if(is_protected, greatest(floor_vnd - merit, 0), 0)                               AS topup
    FROM mart_creator_month AS m FINAL
    LEFT JOIN
    (
        SELECT creator_id, sum(merit_vnd_exact) AS merit
        FROM dss_run_creator_category
        WHERE run_id = 'RUN-202609-001'
        GROUP BY creator_id
    ) AS c ON c.creator_id = m.creator_id
    WHERE m.snapshot_id = 'SNAP-202609-01'
) AS m;
