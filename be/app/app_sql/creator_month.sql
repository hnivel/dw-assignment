-- Creator-level inputs of a snapshot that the payout builder needs besides Q3.
SELECT creator_id, tier_at_start, segment_at_start, dominant_category_code, payout_prev_vnd, carry_in_vnd,
       audit_adjustment_vnd
FROM mart_creator_month FINAL
WHERE snapshot_id = {snapshot_id:String};
