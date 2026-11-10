-- finance.sql: monthly fund budgets (S5) and impression capacity forecasts (S2).
-- Parameters: batch_id (String)

-- Fund budgets of this batch and retried rows; the latest update of a month wins.
INSERT INTO fact_fund_budget_month
SELECT month_key, fund_vnd, reserve_ratio, approved_by, approved_date,
       {batch_id:String}, now64(3), toUnixTimestamp64Milli(updated_at)
FROM stg_fin_fund_budget
WHERE reject_rule = ''
  AND (_batch_id = {batch_id:String}
       OR row_key IN (SELECT row_key FROM stg_rejected FINAL WHERE source_table = 'fund_budget' AND NOT resolved));

-- Capacity forecasts of this batch and retried rows; the latest forecast of a month and surface wins.
INSERT INTO fact_capacity_forecast_month
SELECT month_key, surface_code, forecast_impressions,
       {batch_id:String}, now64(3), toUnixTimestamp64Milli(ifNull(created_at, toDateTime64(0, 3, 'UTC')))
FROM stg_cd_capacity_forecast
WHERE reject_rule = ''
  AND (_batch_id = {batch_id:String}
       OR row_key IN (SELECT row_key FROM stg_rejected FINAL WHERE source_table = 'capacity_forecast' AND NOT resolved));
