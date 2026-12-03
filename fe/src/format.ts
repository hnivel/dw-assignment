export type Kind = 'vnd' | 'vndShort' | 'change' | 'share' | 'int' | 'num' | 'times' | 'text' | 'datetime' | 'bool' | 'segment' | 'scenario' | 'million' | 'category' | 'status'

const LABELS: Record<string, [string, Kind]> = {
  audit_as_of: ['Fraud checks counted up to', 'datetime'], created_by: ['Prepared by', 'text'], created_at: ['Prepared', 'datetime'],
  decided_by: ['Decided by', 'text'], changed_at: ['When', 'datetime'], object_id: ['Item', 'text'],
  from_status: ['From', 'status'], to_status: ['To', 'status'], user_id: ['By', 'text'], comment: ['Comment', 'text'],
  scenario: ['Approach', 'scenario'], policy_version: ['Policy version', 'int'],
  creator_id: ['Creator', 'text'], tier_at_start: ['Tier', 'text'], dominant_category_code: ['Main category', 'category'],
  is_protected: ['Protected', 'bool'], payout_gross_vnd: ['Payout (VND)', 'vnd'], payout_prev_vnd: ['Last month (VND)', 'vnd'],
  change_ratio: ['Change', 'change'], category_code: ['Category', 'category'],
  gross_qviews: ['Qualified views', 'int'], invalid_qviews: ['Removed as fraud', 'int'], held_qviews: ['Held for checks', 'int'],
  released_qviews: ['Released from earlier months', 'int'], completion_ratio: ['Avg. completion', 'share'],
  engagement_bonus_ratio: ['Engagement bonus', 'share'], rpm_vnd: ['Rate per 1,000 views (VND)', 'vnd'],
  merit_vnd_exact: ['Earned on views (VND)', 'vnd'],
  creators: ['Creators', 'int'], median_change: ['Median change', 'change'], p10_change: ['Worst 10%', 'change'],
  below_floor: ['Below floor', 'int'], segment_code: ['Creator group', 'segment'],
  t1_at_start: ['Tier 1 at quarter start', 'int'], churned: ['Left or inactive', 'int'], churn_rate: ['Churn rate', 'share'],
  cohort_joined_date: ['Joined', 'text'], impressions_90d: ['Impressions, first 90 days', 'int'],
  videos_90d: ['Videos, first 90 days', 'int'], income_90d: ['Income, first 90 days', 'vnd'], graduated: ['Graduated', 'bool'],
  model_version: ['Model version', 'text'], experiment_bucket: ['Test group', 'text'], impressions: ['Impressions', 'int'],
  click_rate: ['Click rate', 'share'], median_dwell_ms: ['Median dwell, ms', 'int'], creators_reached: ['Creators reached', 'int'],
  top10_share: ['Traffic share of top 10% creators', 'share'], gini: ['Gini of impressions', 'num'],
  device_type: ['Device', 'text'], app_minor_version: ['App version', 'text'], plays: ['Plays', 'int'],
  avg_completion: ['Avg. completion', 'share'], qualified_share: ['Plays over 5 s', 'share'],
  province_code: ['Province', 'text'], total_payout_vnd: ['Total payout (VND)', 'vnd'], median_payout_vnd: ['Median payout (VND)', 'vnd'],
  source: ['Source', 'text'], p95_delay_hours: ['Delay until loaded, 95th percentile (hours)', 'num'],
}

export const SEGMENTS: Record<string, string> = { NEW: 'New creators', T1: 'Tier 1', T2: 'Tier 2', T3: 'Tier 3' }
export const SCENARIOS: Record<string, string> = {
  DSS_LP: 'Recommended', B2_UNIFORM: 'Same cut for all', B1_KEEP_RPM: "Keep last month's rates",
}
export const CATEGORIES: Record<string, string> = { EDU: 'Education', TECH: 'Tech', MUSIC: 'Music', ENT: 'Entertainment', GENERAL: 'General' }
export const STATUS: Record<string, string> = { DRAFT: 'Draft', SUBMITTED: 'Submitted', APPROVED: 'Approved', REJECTED: 'Rejected', PAID: 'Paid' }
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
    case 'change': {
      if (Number.isNaN(n)) return '-'
      const percent = Math.abs(n * 100).toFixed(1)
      return `${percent === '0.0' ? '' : n > 0 ? '+' : '−'}${percent}%`
    }
    case 'share': return Number.isNaN(n) ? '-' : `${(n * 100).toFixed(1)}%`
    case 'int': return Number.isNaN(n) ? String(value) : Math.round(n).toLocaleString('en-US')
    case 'num': return Number.isNaN(n) ? String(value) : n.toLocaleString('en-US', { maximumFractionDigits: 2 })
    case 'million': return Number.isNaN(n) ? '-' : `${n.toLocaleString('en-US', { maximumFractionDigits: 1, minimumFractionDigits: 1 })} M`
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

export const isNumeric = (kind: Kind) => ['vnd', 'vndShort', 'change', 'share', 'int', 'num', 'times', 'million'].includes(kind)

export const monthName = (monthKey: number) =>
  new Date(Math.floor(monthKey / 100), (monthKey % 100) - 1, 1).toLocaleString('en-GB', { month: 'long', year: 'numeric' })

export type PolicyField = { key: string; title: string; percent?: boolean; step: number; min?: number; max?: number }

export const BUDGET_POLICY: PolicyField[] = [
  { key: 'fund_vnd', title: 'Monthly fund (VND)', step: 100_000_000 },
  { key: 'reserve_ratio', title: 'Held back for late fraud', percent: true, step: 1 },
  { key: 'floor_ratio', title: 'Protected creators keep at least', percent: true, step: 1 },
]

export const D_MIN: PolicyField = { key: 'd_min', title: 'Impressions per new creator (d_min)', step: 50_000 }

export const PLAN_POLICY: PolicyField[] = [...BUDGET_POLICY, D_MIN]

export const TIERS = ['T1', 'T2', 'T3']

export const TIER_BAND_COLUMNS = [
  { prefix: 'psi', title: 'Keeps at least, of last month', step: 5 },
  { prefix: 'upper_band', title: 'Reaches at most, of last month', step: 5, min: 100, max: 300 },
  { prefix: 'min_share', title: 'Minimum share of all traffic', step: 1 },
]

export const TIER_BANDS: PolicyField[] = TIERS.flatMap((tier) => TIER_BAND_COLUMNS.map((c) => ({
  key: `${c.prefix}_${tier.toLowerCase()}`, title: `${tier} ${c.title}`, percent: true, step: c.step, min: c.min, max: c.max,
})))

export const PAYOUT_RULES: PolicyField[] = [
  { key: 'min_videos', title: 'Videos per month to count as active', step: 1 },
  { key: 'rpm_min_vnd', title: 'Lowest rate per 1,000 views (VND)', step: 500 },
  { key: 'bonus_max_ratio', title: 'Largest engagement bonus', percent: true, step: 1 },
  { key: 'cr_low_ratio', title: 'Bonus starts at completion of', percent: true, step: 5 },
  { key: 'cr_high_ratio', title: 'Full bonus at completion of', percent: true, step: 5 },
  { key: 'topup_tolerance', title: 'Extra top-up allowed to keep rates steady', percent: true, step: 1 },
]

export const policyToForm = (policy: Record<string, unknown>, fields: PolicyField[]) =>
  Object.fromEntries(fields.map((f) => [f.key, Number(policy[f.key]) * (f.percent ? 100 : 1)]))

export const formToPolicy = (values: Record<string, number>, fields: PolicyField[]) =>
  Object.fromEntries(fields.map((f) => [f.key, values[f.key] / (f.percent ? 100 : 1)]))

export type CategoryRule = { category: string; reference: string; ratio: number }

export const POLICY_FIELDS = [...PLAN_POLICY, ...TIER_BANDS, ...PAYOUT_RULES]
export const PLAN_TRIAL_KEYS = [...PLAN_POLICY, ...TIER_BANDS].map((f) => f.key)
export const PAY_TRIAL_KEYS = [...BUDGET_POLICY, ...PAYOUT_RULES].map((f) => f.key).concat('category_rules')

type PolicyForm = Record<string, number> & { category_rules?: CategoryRule[] }

export const policyFormValues = (policy: Record<string, unknown>) =>
  ({ ...policyToForm(policy, POLICY_FIELDS), category_rules: (policy.category_rules ?? []) as CategoryRule[] })

export const formValuesToPolicy = (values: PolicyForm): Record<string, unknown> => ({
  ...formToPolicy(values, POLICY_FIELDS),
  category_rules: (values.category_rules ?? []).map(({ category, reference, ratio }) => ({ category, reference, ratio: Number(ratio) })),
})

// A trial endpoint accepts only its own model's fields, so the overrides are the accepted fields edited in the form.
export function trialOverrides(values: PolicyForm, policy: Record<string, unknown>, keys: string[]) {
  const edited = formValuesToPolicy(values)
  const base = formValuesToPolicy(policyFormValues(policy) as PolicyForm)
  return Object.fromEntries(keys.filter((k) => JSON.stringify(edited[k]) !== JSON.stringify(base[k])).map((k) => [k, edited[k]]))
}

export const formatCategoryRules = (rules: unknown) => {
  const list = (rules ?? []) as CategoryRule[]
  return list.length
    ? list.map((r) => `${CATEGORIES[r.category] ?? r.category} ≥ ${Number(r.ratio)} × ${CATEGORIES[r.reference] ?? r.reference}`).join('; ')
    : 'None'
}

export const USER_NAMES: Record<string, string> = { analyst: 'Lan (Analyst)', approver: 'Minh (Approver)', finance: 'Hoa (Finance)' }
export const userName = (id: unknown) => (id == null || id === '' ? '-' : USER_NAMES[String(id)] ?? String(id))

export const CHECK_LABELS: Record<string, string> = {
  DQ_NO_CREATOR: 'Events whose creator is not known yet',
  DQ_LAYERS: 'View counts agree between loading layers',
  DQ_UNMAPPED: 'Views on videos without a known category',
  DQ_BUDGET: 'The fund for the month is set and reasonable',
  DQ_PENDING: 'Views still waiting for fraud checks',
  DQ_RUN_DUPLICATE: 'Duplicate lines in stored payout calculations, all months',
}
