-- finance_month.sql: rebuild one month of fact_finance_payout_month from the latest Finance copy and swap it in,
-- so creators Finance removed from a re-sent month disappear too.
-- Parameters: batch_id (String), month (UInt32, yyyymm)

DROP TABLE IF EXISTS tmp_fact_finance_payout_month;

CREATE TABLE tmp_fact_finance_payout_month AS fact_finance_payout_month;

-- The month's payouts; the creator version is the one valid on the month's last day.
INSERT INTO tmp_fact_finance_payout_month
SELECT p.month_key, k.creator_key, p.gross_payout_vnd, p.topup_vnd, p.adjustment_vnd, p.tax_withheld_vnd,
       p.net_paid_vnd, p.payment_date, p.payment_status, p.bank_ref, p.dss_run_id,
       {batch_id:String}, now64(3), toUnixTimestamp64Milli(p.updated_at)
FROM (SELECT * FROM stg_fin_creator_payout
      WHERE reject_rule = '' AND month_key = {month:UInt32}
        AND _batch_id = (SELECT argMax(_batch_id, _ingested_at) FROM raw_fin_creator_payout)) AS p
ASOF LEFT JOIN (SELECT creator_id, valid_from, creator_key FROM dim_creator FINAL) AS k
    ON k.creator_id = p.creator_id AND p.month_end >= k.valid_from
SETTINGS join_use_nulls = 0;

ALTER TABLE fact_finance_payout_month REPLACE PARTITION {month:UInt32} FROM tmp_fact_finance_payout_month;

DROP TABLE tmp_fact_finance_payout_month;
