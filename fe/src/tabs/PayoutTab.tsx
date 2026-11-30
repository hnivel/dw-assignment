import { useEffect, useMemo, useState } from 'react'
import { App, Button, Drawer, InputNumber, Segmented, Select, Space } from 'antd'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, type Row } from '../api'
import { DataTable } from '../DataTable'
import { CATEGORIES, format, formatCategoryRules, formatPolicy, PAYOUT_RULES, PLAN_POLICY, SCENARIOS, type Kind } from '../format'
import { DecisionButtons, KpiStrip, PageHead, ResultPill, Section, StatusPill, useAction } from '../ui'
import type { MonthOverview, TabProps } from './types'

type Compare = { runs: Row[]; kpis: Row[]; rpm: Row[]; income: Row[] }
type Reproduction = { matches: boolean; creators: number; max_diff_vnd: number }
type SeekAnswer = { topup_vnd: number; max_rate_cut: number; floor_ratio?: number; current_floor_ratio?: number
  budget_vnd?: number; current_budget_vnd?: number }

const KPIS: [string, string, Kind][] = [
  ['budget_accuracy', 'Budget used', 'share'],
  ['floor_violations', 'Protected creators below their floor', 'int'],
  ['merit_share', 'Share paid on views (not top-up)', 'share'],
  ['max_rpm_change', 'Largest rate change vs last month', 'share'],
  ['protected_creators', 'Protected creators', 'int'],
  ['creators_paid', 'Creators paid', 'int'],
  ['category_rules_broken', 'Category priority rules broken', 'int'],
]
const SCENARIO_ORDER = ['DSS_LP', 'B2_UNIFORM', 'B1_KEEP_RPM']
const BAR_COLORS = ['#CFCBBE', '#C96442', '#8A8880', '#5E6E7A']
const AXIS_TICK = { fontSize: 12, fill: '#6B6A65' }

const isBad = (kpi: string, v: number) => (kpi === 'budget_accuracy' && v > 1.005)
  || ((kpi === 'floor_violations' || kpi === 'category_rules_broken') && v > 0)

export function PayoutTab({ month, version, refresh, user }: TabProps) {
  const { message } = App.useApp()
  const { busy, run } = useAction(refresh, message)
  const [overview, setOverview] = useState<MonthOverview>()
  const [compare, setCompare] = useState<Compare>()
  const [incomeBy, setIncomeBy] = useState<'tier' | 'category'>('tier')
  const [detailRun, setDetailRun] = useState<string>()
  const [creators, setCreators] = useState<Row[]>([])
  const [creator, setCreator] = useState<Row>()
  const [explain, setExplain] = useState<Row[]>([])
  const [reproduced, setReproduced] = useState<Record<string, Reproduction>>({})
  const seekFloor = useAction(() => undefined, message)
  const seekFund = useAction(() => undefined, message)
  const [topupLimit, setTopupLimit] = useState(50)
  const [floorAnswer, setFloorAnswer] = useState<SeekAnswer | null>()
  const [cutLimit, setCutLimit] = useState(15)
  const [fundAnswer, setFundAnswer] = useState<SeekAnswer | null>()

  useEffect(() => {
    api.get<MonthOverview>(`/api/months/${month}/overview`).then(setOverview)
    api.get<Compare>(`/api/months/${month}/compare`).then(setCompare)
  }, [month, version])

  const latest = useMemo(() => {
    const byScenario: Record<string, Row> = {}
    for (const r of compare?.runs ?? []) byScenario[String(r.scenario)] = r
    return SCENARIO_ORDER.filter((s) => byScenario[s]).map((s) => byScenario[s])
  }, [compare])
  const recommended = latest.find((r) => r.scenario === 'DSS_LP')

  useEffect(() => { setDetailRun(recommended ? String(recommended.run_id) : undefined) }, [recommended])
  useEffect(() => { setFloorAnswer(undefined); setFundAnswer(undefined) }, [recommended?.run_id])

  const askFloor = () => seekFloor.run('Answer ready', async () => {
    setFloorAnswer(await api.post<SeekAnswer | null>(`/api/runs/${recommended?.run_id}/seek-floor`, { max_topup_vnd: topupLimit * 1e6 }))
  })
  const askFund = () => seekFund.run('Answer ready', async () => {
    setFundAnswer(await api.post<SeekAnswer | null>(`/api/runs/${recommended?.run_id}/seek-fund`, { max_rate_cut: cutLimit / 100 }))
  })
  const effects = (a: SeekAnswer) => `Top-up ${format(a.topup_vnd, 'vndShort')} VND; largest rate cut ${format(a.max_rate_cut, 'share')}.`
  useEffect(() => {
    if (detailRun) api.get(`/api/runs/${detailRun}/creators?limit=200`).then(setCreators)
  }, [detailRun])

  const kpi = (runId: unknown, name: string) =>
    Number(compare?.kpis.find((k) => k.run_id === runId && k.kpi_name === name)?.value ?? NaN)

  const comparison = KPIS.map(([key, title, kind]) => Object.fromEntries([
    ['kpi', title], ...latest.map((r) => [String(r.run_id), { value: kpi(r.run_id, key), kind, key }]),
  ]))

  const rates = Object.keys(CATEGORIES).map((c) => {
    const row: Row = { category: CATEGORIES[c] }
    for (const r of latest) {
      const rate = compare?.rpm.find((x) => x.run_id === r.run_id && x.category_code === c)
      if (rate) { row['Last month'] = Number(rate.rpm_prev_vnd); row[SCENARIOS[String(r.scenario)]] = Number(rate.rpm_vnd) }
    }
    return row
  })

  const income = (compare?.income ?? [])
    .filter((r) => latest.some((l) => l.run_id === r.run_id))
    .filter((r) => (incomeBy === 'tier' ? r.tier_at_start : r.dominant_category_code))
    .map((r) => ({ ...r, approach: SCENARIOS[String(latest.find((l) => l.run_id === r.run_id)?.scenario)] }))

  const snapshot = overview?.snapshots[overview.snapshots.length - 1]
  const policy = overview?.policies[overview.policies.length - 1]

  const openCreator = (row: Row) => {
    setCreator(row)
    setExplain([])
    api.get(`/api/runs/${detailRun}/creators/${row.creator_id}`).then(setExplain)
  }

  const reproduce = (runId: string) => run('Run reproduced', async () => {
    const result = await api.post<Reproduction>(`/api/runs/${runId}/rerun`)
    setReproduced((current) => ({ ...current, [runId]: result }))
  })

  const first = explain[0]

  return (
    <>
      <PageHead
        title="Payouts"
        actions={user === 'analyst' && (
          <Button type="primary" size="large" loading={busy} disabled={!snapshot || !policy}
            onClick={() => run('Payouts calculated', () => api.post('/api/runs', {
              snapshot_id: snapshot?.snapshot_id, policy_id: policy?.policy_id, policy_version: policy?.version,
            }))}>Calculate payouts</Button>
        )}
      />
      {!snapshot && <div className="notice">Freeze the month data first (Pay, Month data).</div>}
      {snapshot && !snapshot.dq_passed && <div className="notice bad">The frozen month failed the quality gate. Payouts can be calculated for review but not approved.</div>}

      {recommended && (
        <KpiStrip items={[
          { label: 'Budget used', value: format(kpi(recommended.run_id, 'budget_accuracy'), 'share'), note: 'Recommended split' },
          { label: 'Protected creators below floor', value: format(kpi(recommended.run_id, 'floor_violations'), 'int'),
            tone: kpi(recommended.run_id, 'floor_violations') > 0 ? 'bad' : 'good', note: `of ${format(kpi(recommended.run_id, 'protected_creators'), 'int')} protected` },
          { label: 'Paid on views', value: format(kpi(recommended.run_id, 'merit_share'), 'share'), note: 'The rest is top-up' },
          { label: 'Status', value: format(recommended.status, 'status'), tone: ['APPROVED', 'PAID'].includes(String(recommended.status)) ? 'good' : undefined,
            note: recommended.status === 'PAID' ? 'Creators have been paid' : 'Recommended split' },
        ]} />
      )}

      <Section title="Policy" sub={policy ? `Version ${policy.version}, saved by ${policy.created_by}. Change it on the Plan page.` : 'No policy for this month'}>
        <dl className="facts">
          {policy && [...PLAN_POLICY, ...PAYOUT_RULES].map((f) => (
            <div key={f.key}><dt>{f.title}</dt><dd>{formatPolicy(f, policy[f.key])}</dd></div>
          ))}
          {policy && <div><dt>Category priorities</dt><dd>{formatCategoryRules(policy.category_rules)}</dd></div>}
        </dl>
      </Section>

      <Section title="The three approaches" sub="Latest calculation of each approach this month" flush>
        <DataTable rows={latest} empty="No payouts calculated yet" columns={[
          { key: 'scenario', title: 'Approach', render: (r) => <span className={r.scenario === 'DSS_LP' ? 'recommended' : undefined}>{format(r.scenario, 'scenario')}</span> },
          { key: 'solver_status', title: 'Result', render: (r) => <ResultPill result={r.solver_status} /> },
          { key: 'status', title: 'Status', render: (r) => <StatusPill status={r.status} /> },
          {
            key: 'actions', title: '', render: (r) => (
              <Space size={6} wrap>
                <DecisionButtons kind="runs" item={r} user={user} run={run} />
                {r.status === 'APPROVED' && user === 'finance' && (
                  <Button size="small" type="primary" onClick={() => run('Creators paid', () => api.post(`/api/runs/${r.run_id}/pay`))}>Pay creators</Button>
                )}
                {['APPROVED', 'PAID'].includes(String(r.status)) && <Button size="small" href={`/api/runs/${r.run_id}/export`}>Download payout file</Button>}
                <Button size="small" type="text" onClick={() => reproduce(String(r.run_id))}>Reproduce this run</Button>
              </Space>
            ),
          },
          {
            key: 'reproduced', title: 'Reproduction', render: (r) => {
              const result = reproduced[String(r.run_id)]
              if (!result) return <span className="muted">-</span>
              return result.matches
                ? <span className="cell-good">Reproduced exactly ({format(result.creators, 'int')} creators)</span>
                : <span className="cell-bad">Differs by up to {format(result.max_diff_vnd, 'vnd')} VND</span>
            },
          },
        ]} />
      </Section>

      <div className="grid-even">
        <Section title="Comparison" sub="Red marks a broken rule: over budget or a protected creator below the floor" flush>
          <DataTable rows={comparison} columns={[
            { key: 'kpi', title: '' },
            ...latest.map((r) => ({
              key: String(r.run_id), title: SCENARIOS[String(r.scenario)], kind: 'num' as Kind,
              render: (row: Row) => {
                const cell = row[String(r.run_id)] as { value: number; kind: Kind; key: string }
                return <span className={`num ${isBad(cell.key, cell.value) ? 'cell-bad' : ''}`}>{format(cell.value, cell.kind)}</span>
              },
            })),
          ]} empty="No payouts calculated yet" />
        </Section>

        <Section title="Rate per 1,000 views" sub="Last month and each approach, by category (VND)">
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={rates} barGap={2} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="#F0EEE6" />
              <XAxis dataKey="category" tickLine={false} axisLine={{ stroke: '#DEDCD1' }} tick={AXIS_TICK} />
              <YAxis tickLine={false} axisLine={false} tick={AXIS_TICK} tickFormatter={(v: number) => v.toLocaleString('en-US')} />
              <Tooltip formatter={(v: number) => `${Math.round(v).toLocaleString('en-US')} VND`} cursor={{ fill: '#FAF9F5' }} />
              <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
              {['Last month', ...latest.map((r) => SCENARIOS[String(r.scenario)])].map((name, i) =>
                <Bar key={name} dataKey={name} fill={BAR_COLORS[i % BAR_COLORS.length]} maxBarSize={20} radius={[3, 3, 0, 0]} isAnimationActive={false} />)}
            </BarChart>
          </ResponsiveContainer>
        </Section>
      </div>

      {recommended && recommended.solver_status === 'OPTIMAL' && (
        <Section title="Goal seeking" sub="Start from a target and get the policy setting that reaches it, on this month's frozen data">
          <div className="ask">
            <div className="ask-card">
              <h3>Highest floor within a top-up limit</h3>
              <p className="note" style={{ marginTop: 0 }}>How high can the protected creators' floor be if Finance accepts at most this much top-up?</p>
              <Space wrap>
                <span>Top-up limit</span>
                <InputNumber style={{ width: 150 }} value={topupLimit} onChange={(v) => setTopupLimit(v ?? 0)} min={0} addonAfter="M VND" />
                <Button onClick={askFloor} loading={seekFloor.busy}>Calculate</Button>
              </Space>
              {floorAnswer === null && <div className="answer">No floor keeps the top-up within this limit.</div>}
              {floorAnswer && <div className="answer">
                <div>Highest floor: {format(floorAnswer.floor_ratio, 'share')} of the mean pay of the last three months (policy: {format(floorAnswer.current_floor_ratio, 'share')}).</div>
                <div className="muted">{effects(floorAnswer)}</div>
              </div>}
            </div>
            <div className="ask-card">
              <h3>Budget that limits the rate cut</h3>
              <p className="note" style={{ marginTop: 0 }}>How much budget is needed so that no category rate falls by more than this share against last month?</p>
              <Space wrap>
                <span>Largest rate cut</span>
                <InputNumber style={{ width: 120 }} value={cutLimit} onChange={(v) => setCutLimit(v ?? 0)} min={0} max={100} addonAfter="%" />
                <Button onClick={askFund} loading={seekFund.busy}>Calculate</Button>
              </Space>
              {fundAnswer === null && <div className="answer">Not reachable within twice the current budget.</div>}
              {fundAnswer && <div className="answer">
                <div>Budget needed: {format(Number(fundAnswer.budget_vnd) / 1e9, 'num')} bn VND (now {format(Number(fundAnswer.current_budget_vnd) / 1e9, 'num')} bn VND).</div>
                <div className="muted">{effects(fundAnswer)}</div>
              </div>}
            </div>
          </div>
        </Section>
      )}

      <Section title="How creator income changes" sub="Compared with last month's payout"
        extra={<Segmented value={incomeBy} onChange={(v) => setIncomeBy(v as 'tier' | 'category')}
          options={[{ value: 'tier', label: 'By tier' }, { value: 'category', label: 'By main category' }]} />} flush>
        <DataTable rows={income} columns={[
          { key: 'approach', title: 'Approach' },
          incomeBy === 'tier' ? 'tier_at_start' : 'dominant_category_code',
          'creators', 'median_change', 'p10_change',
          { key: 'below_floor', render: (r) => <span className={`num ${Number(r.below_floor) > 0 ? 'cell-bad' : ''}`}>{format(r.below_floor, 'int')}</span> },
        ]} />
      </Section>

      <Section title="Creators" sub="Largest payouts first. Click a creator to see how the payout was built."
        extra={<Select style={{ width: 240 }} value={detailRun} onChange={setDetailRun} placeholder="Choose an approach"
          options={latest.map((r) => ({ value: String(r.run_id), label: SCENARIOS[String(r.scenario)] }))} />} flush>
        <DataTable rows={creators} onRowClick={openCreator}
          columns={['creator_id', 'tier_at_start', 'dominant_category_code', 'is_protected', 'payout_prev_vnd', 'payout_gross_vnd', 'change_ratio']} />
      </Section>

      <Drawer width={1120} open={Boolean(creator)} onClose={() => setCreator(undefined)}
        title={creator ? `Creator ${creator.creator_id}` : ''}>
        {creator && (
          <>
            <KpiStrip items={[
              { label: 'Payout', value: format(first?.payout_gross_vnd ?? creator.payout_gross_vnd, 'vndShort'), note: `Last month ${format(creator.payout_prev_vnd, 'vndShort')}` },
              { label: 'Earned on views', value: format(explain.reduce((s, r) => s + Number(r.merit_vnd_exact), 0), 'vndShort') },
              { label: 'Top-up', value: format(first?.topup_vnd_exact, 'vndShort'), tone: Number(first?.topup_vnd_exact) > 0 ? 'warn' : undefined,
                note: first?.topup_reason ? String(first.topup_reason) : 'Paid to keep a protected creator at the floor' },
              { label: 'Fraud correction', value: format(first?.audit_adjustment_vnd, 'vndShort'), note: 'Late fraud findings from earlier months' },
            ]} />
            <Section title="Per category" flush>
              <DataTable rows={explain} columns={['category_code', 'gross_qviews', 'invalid_qviews', 'held_qviews',
                'released_qviews', 'completion_ratio', 'engagement_bonus_ratio', 'rpm_vnd', 'merit_vnd_exact']} />
            </Section>
            <p className="note">Earned on views = paid views (after removing fraud and holding views still under check) × (1 + engagement bonus) × rate per 1,000 views. Payout = earned on views + top-up + fraud correction.</p>
          </>
        )}
      </Drawer>
    </>
  )
}
