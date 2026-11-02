-- Settlement ledger of an approved payout run (dw-schema.md, Q11 note). Parameters: run_id, month_start,
-- month_end, tau. Three writes: PAID/HELD days of the month, RELEASED earlier held days, ADJUSTED earlier paid days.

INSERT INTO dss_settlement_ledger
WITH
audit AS (
    SELECT creator_id, traffic_date,
           argMax(account_status, (recorded_at, revision))        AS status,
           argMax(invalid_traffic_ratio, (recorded_at, revision)) AS ivt
    FROM fact_fraud_audit_version
    WHERE recorded_at <= {tau:DateTime64(3)} AND traffic_date BETWEEN {month_start:Date} AND {month_end:Date}
    GROUP BY creator_id, traffic_date
),
rate AS (
    SELECT c.creator_id AS creator_id, c.category_code AS category_code,
           toDecimal64(toFloat64(r.rpm_vnd) * (1 + toFloat64(c.engagement_bonus_ratio)), 6) AS rate_vnd_per_k
    FROM dss_run_creator_category AS c
    INNER JOIN dss_run_category_rpm AS r ON r.run_id = c.run_id AND r.category_code = c.category_code
    INNER JOIN dss_run_creator_payout AS p ON p.run_id = c.run_id AND p.creator_id = c.creator_id
    WHERE c.run_id = {run_id:String} AND p.is_eligible
)
SELECT {run_id:String}, d.creator_id, d.category_code, d.date,
       if(a.status = '', 'HELD', 'PAID'),
       if(a.status = '', toDecimal128(0, 6), toDecimal128(d.qualified_views, 0) * (1 - a.ivt)),
       d.qualified_views,
       if(a.status = '', NULL, t.rate_vnd_per_k),
       if(a.status = '', toDecimal128(0, 12), toDecimal128(d.qualified_views, 0) * (1 - a.ivt) / 1000 * t.rate_vnd_per_k),
       now64(3)
FROM fact_creator_category_daily AS d FINAL
INNER JOIN rate AS t ON t.creator_id = d.creator_id AND t.category_code = d.category_code
LEFT JOIN audit AS a ON a.creator_id = d.creator_id AND a.traffic_date = d.date
WHERE d.date BETWEEN {month_start:Date} AND {month_end:Date} AND a.status IN ('', 'CLEAN', 'FLAGGED')
SETTINGS join_use_nulls = 0;

INSERT INTO dss_settlement_ledger
WITH
audit AS (
    SELECT creator_id, traffic_date,
           argMax(account_status, (recorded_at, revision))        AS status,
           argMax(invalid_traffic_ratio, (recorded_at, revision)) AS ivt
    FROM fact_fraud_audit_version
    WHERE recorded_at <= {tau:DateTime64(3)} AND traffic_date < {month_start:Date}
    GROUP BY creator_id, traffic_date
),
rate AS (
    SELECT c.creator_id AS creator_id, c.category_code AS category_code,
           toDecimal64(toFloat64(r.rpm_vnd) * (1 + toFloat64(c.engagement_bonus_ratio)), 6) AS rate_vnd_per_k
    FROM dss_run_creator_category AS c
    INNER JOIN dss_run_category_rpm AS r ON r.run_id = c.run_id AND r.category_code = c.category_code
    INNER JOIN dss_run_creator_payout AS p ON p.run_id = c.run_id AND p.creator_id = c.creator_id
    WHERE c.run_id = {run_id:String} AND p.is_eligible
),
held_days AS (
    SELECT creator_id, category_code, traffic_date, argMax(gross_qviews, recorded_at) AS gross_qviews
    FROM dss_settlement_ledger
    WHERE traffic_date < {month_start:Date}
    GROUP BY creator_id, category_code, traffic_date
    HAVING argMax(settlement_type, recorded_at) = 'HELD'
)
SELECT {run_id:String}, h.creator_id, h.category_code, h.traffic_date, 'RELEASED',
       toDecimal128(h.gross_qviews, 0) * (1 - a.ivt), h.gross_qviews, t.rate_vnd_per_k,
       toDecimal128(h.gross_qviews, 0) * (1 - a.ivt) / 1000 * t.rate_vnd_per_k, now64(3)
FROM held_days AS h
INNER JOIN audit AS a ON a.creator_id = h.creator_id AND a.traffic_date = h.traffic_date
INNER JOIN rate AS t ON t.creator_id = h.creator_id AND t.category_code = h.category_code
WHERE a.status IN ('CLEAN', 'FLAGGED');

INSERT INTO dss_settlement_ledger
WITH
audit AS (
    SELECT creator_id, traffic_date,
           argMax(account_status, (recorded_at, revision))        AS status,
           argMax(invalid_traffic_ratio, (recorded_at, revision)) AS ivt
    FROM fact_fraud_audit_version
    WHERE recorded_at <= {tau:DateTime64(3)} AND traffic_date < {month_start:Date}
    GROUP BY creator_id, traffic_date
),
paid AS (
    SELECT creator_id, category_code, traffic_date,
           sum(qviews_settled)                                                             AS paid_qviews,
           argMinIf(gross_qviews, recorded_at, settlement_type IN ('PAID', 'RELEASED'))    AS gross_at_payment,
           argMinIf(rate_vnd_per_k, recorded_at, settlement_type IN ('PAID', 'RELEASED'))  AS first_rate
    FROM dss_settlement_ledger
    WHERE traffic_date < {month_start:Date}
    GROUP BY creator_id, category_code, traffic_date
    HAVING countIf(settlement_type IN ('PAID', 'RELEASED')) > 0
)
SELECT {run_id:String}, creator_id, category_code, traffic_date, 'ADJUSTED', delta, gross_at_payment, first_rate,
       delta / 1000 * ifNull(first_rate, 0), now64(3)
FROM
(
    SELECT p.creator_id AS creator_id, p.category_code AS category_code, p.traffic_date AS traffic_date,
           p.gross_at_payment AS gross_at_payment, p.first_rate AS first_rate,
           if(a.status IN ('CLEAN', 'FLAGGED'), toDecimal128(p.gross_at_payment, 0) * (1 - a.ivt), toDecimal128(0, 6))
             - p.paid_qviews AS delta
    FROM paid AS p
    INNER JOIN audit AS a ON a.creator_id = p.creator_id AND a.traffic_date = p.traffic_date
)
WHERE delta != 0;
