-- Creators of a payout run, largest payout first (for picking a creator to explain).
SELECT creator_id, tier_at_start, dominant_category_code, is_protected, payout_gross_vnd, payout_prev_vnd, change_ratio
FROM dss_run_creator_payout
WHERE run_id = {run_id:String}
ORDER BY payout_gross_vnd DESC
LIMIT {limit:UInt32};
