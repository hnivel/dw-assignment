export type Kind = 'vnd' | 'vndShort' | 'change' | 'share' | 'int' | 'num' | 'times' | 'text' | 'datetime' | 'bool' | 'segment' | 'scenario' | 'category' | 'status'

const LABELS: Record<string, [string, Kind]> = {
  snapshot_id: ['Snapshot', 'text'], audit_as_of: ['Fraud checks counted up to', 'datetime'], dq_passed: ['Data checks', 'bool'],
  created_by: ['Prepared by', 'text'], created_at: ['Prepared', 'datetime'], decided_by: ['Decided by', 'text'],
  check_name: ['Check', 'text'], target_table: ['Applies to', 'text'], metric_value: ['Measured', 'num'],
  threshold: ['Limit', 'num'], changed_at: ['When', 'datetime'], object_id: ['Item', 'text'], from_status: ['From', 'status'],
  to_status: ['To', 'status'], user_id: ['By', 'text'], comment: ['Comment', 'text'],
  run_id: ['Run', 'text'], scenario: ['Approach', 'scenario'], policy_version: ['Policy version', 'int'],
  creator_id: ['Creator', 'text'], tier_at_start: ['Tier', 'text'], dominant_category_code: ['Main category', 'category'],
  is_protected: ['Protected', 'bool'], payout_gross_vnd: ['Payout', 'vnd'], payout_prev_vnd: ['Last month', 'vnd'],
  change_ratio: ['Change', 'change'], category_code: ['Category', 'category'],
  gross_qviews: ['Qualified views', 'int'], invalid_qviews: ['Removed as invalid', 'int'], held_qviews: ['Held for checks', 'int'],
  blocked_qviews: ['Blocked (suspended)', 'int'], released_qviews: ['Released from earlier months', 'int'],
  net_qviews_k: ['Paid views, thousands', 'num'], completion_ratio: ['Avg. completion', 'share'],
  engagement_bonus_ratio: ['Engagement bonus', 'share'], weighted_qviews_k: ['Bonus-weighted views, thousands', 'num'],
  rpm_vnd: ['Rate per 1,000 views', 'vnd'], merit_vnd_exact: ['Earned on views', 'vnd'], topup_vnd_exact: ['Top-up', 'vnd'],
  topup_reason: ['Top-up reason', 'text'], audit_adjustment_vnd: ['Fraud correction', 'vnd'], payout_net_vnd: ['Net payout', 'vnd'],
  creators: ['Creators', 'int'], median_change: ['Median change', 'change'], p10_change: ['Worst 10%', 'change'],
  below_floor: ['Below floor', 'int'],
  segment_code: ['Segment', 'segment'], x0_k: ['Impressions, thousands', 'int'],
  w: ['Watch hours per 1,000', 'num'], p: ['Payout per 1,000 (VND)', 'vnd'],
  s_new: ['Min. share for new creators', 'share'], psi: ['Lower band', 'share'], lambda_max: ['Upper band', 'share'],
  tenure_threshold_days: ['New = joined within (days)', 'int'], solver_status: ['Result', 'text'],
  objective_watch_hours: ['Forecast watch hours', 'int'], plan_id: ['Plan', 'text'],
  planned_impressions_k: ['Planned impressions, thousands', 'int'], multiplier: ['vs. last month', 'times'],
  income_change_ratio: ['Income change', 'change'], forecast_watch_hours: ['Forecast watch hours', 'int'],
  forecast_merit_vnd: ['Forecast payout', 'vnd'], forecast_topup_vnd: ['Forecast top-up', 'vnd'],
  is_at_lower_band: ['At lower band', 'bool'], is_at_upper_band: ['At upper band', 'bool'],
  planned_k: ['Planned, thousands', 'int'], delivered_k: ['Delivered, thousands', 'int'], delivery_gap: ['Delivery gap', 'change'],
  actual_merit_vnd: ['Actual payout', 'vnd'], forecast_error: ['Forecast error', 'change'],
  t1_at_start: ['Tier 1 at quarter start', 'int'], churned: ['Left or inactive', 'int'], churn_rate: ['Churn rate', 'share'],
  cohort_joined_date: ['Joined', 'text'], impressions_90d: ['Impressions, first 90 days', 'int'],
  videos_90d: ['Videos, first 90 days', 'int'], income_90d: ['Income, first 90 days', 'vnd'], graduated: ['Graduated', 'bool'],
  model_version: ['Model version', 'text'], experiment_bucket: ['Test group', 'text'], impressions: ['Impressions', 'int'],
  click_rate: ['Click rate', 'share'], median_dwell_ms: ['Median dwell, ms', 'int'], creators_reached: ['Creators reached', 'int'],
  top10_share: ['Traffic share of top 10% creators', 'share'], gini: ['Gini of impressions', 'num'],
  device_type: ['Device', 'text'], app_minor_version: ['App version', 'text'], plays: ['Plays', 'int'],
  avg_completion: ['Avg. completion', 'share'], qualified_share: ['Plays over 5 s', 'share'],
  province_code: ['Province', 'text'], total_payout_vnd: ['Total payout', 'vnd'], median_payout_vnd: ['Median payout', 'vnd'],
  source: ['Source', 'text'], p95_delay_hours: ['Arrival delay, 95th percentile (hours)', 'num'],
}

export const SEGMENTS: Record<string, string> = { NEW: 'New creators', T1: 'Tier 1', T2: 'Tier 2', T3: 'Tier 3' }
export const SCENARIOS: Record<string, string> = {
  DSS_LP: 'Recommended', B2_UNIFORM: 'Same cut for all', B1_KEEP_RPM: "Keep last month's rates",
}
export const CATEGORIES: Record<string, string> = { EDU: 'Education', TECH: 'Tech', MUSIC: 'Music', ENT: 'Entertainment', GENERAL: 'General' }
export const STATUS: Record<string, string> = { DRAFT: 'Draft', SUBMITTED: 'Submitted', APPROVED: 'Approved', REJECTED: 'Rejected' }
export const RESULT: Record<string, string> = { OPTIMAL: 'Calculated', INFEASIBLE: 'Not possible', NOT_APPLICABLE: 'Calculated' }

export const label = (key: string): string =>
  LABELS[key]?.[0] ?? key.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase())

export const kindOf = (key: string): Kind => LABELS[key]?.[0] ? LABELS[key][1] : 'text'

const toNumber = (v: unknown): number => (typeof v === 'number' ? v : typeof v === 'string' && v.trim() !== '' ? Number(v) : NaN)

export function format(value: unknown, kind: Kind): string {
  if (value === null || value === undefined || value === '') return '-'
  const n = toNumber(value)
  switch (kind) {
    case 'vnd': return Number.isNaN(n) ? String(value) : Math.round(n).toLocaleString('en-US')
    case 'vndShort':
      if (Number.isNaN(n)) return String(value)
      if (Math.abs(n) >= 1e9) return `${(n / 1e9).toFixed(2)} bn`
      if (Math.abs(n) >= 1e6) return `${(n / 1e6).toFixed(1)} mn`
      return Math.round(n).toLocaleString('en-US')
    case 'change': return Number.isNaN(n) ? '-' : `${n > 0 ? '+' : n < 0 ? '−' : ''}${Math.abs(n * 100).toFixed(1)}%`
    case 'share': return Number.isNaN(n) ? '-' : `${(n * 100).toFixed(1)}%`
    case 'int': return Number.isNaN(n) ? String(value) : Math.round(n).toLocaleString('en-US')
    case 'num': return Number.isNaN(n) ? String(value) : n.toLocaleString('en-US', { maximumFractionDigits: 2 })
    case 'times': return Number.isNaN(n) ? '-' : `×${n.toFixed(2)}`
    case 'status': return STATUS[String(value)] ?? String(value)
    case 'bool': return value === true || value === 1 || value === 'true' ? 'Yes' : 'No'
    case 'datetime': return new Date(String(value)).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })
    case 'segment': return SEGMENTS[String(value)] ?? String(value)
    case 'scenario': return SCENARIOS[String(value)] ?? String(value)
    case 'category': return CATEGORIES[String(value)] ?? String(value)
    default: return String(value)
  }
}

export const isNumeric = (kind: Kind) => ['vnd', 'vndShort', 'change', 'share', 'int', 'num', 'times'].includes(kind)

export const monthName = (monthKey: number) =>
  new Date(Math.floor(monthKey / 100), (monthKey % 100) - 1, 1).toLocaleString('en-GB', { month: 'long', year: 'numeric' })
