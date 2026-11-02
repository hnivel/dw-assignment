-- Stand-in for the Finance source (S5) on mock data: pays an approved run in full, withholding 10% tax.
INSERT INTO fact_finance_payout_month
SELECT month_key, creator_id, payout_gross_vnd, round(topup_vnd_exact), audit_adjustment_vnd,
       round(payout_net_vnd * 0.1), payout_net_vnd - round(payout_net_vnd * 0.1),
       addDays(addMonths(toDate(concat(toString(month_key), '01')), 1), 9), 'PAID', '', run_id,
       'finance-sim', now64(3), 1
FROM dss_run_creator_payout
WHERE run_id = {run_id:String} AND payout_gross_vnd > 0;
