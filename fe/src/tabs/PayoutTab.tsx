import { useEffect, useMemo, useState } from 'react'
import { App, Button, Col, Drawer, Form, InputNumber, Row as GridRow, Segmented, Select, Space } from 'antd'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, type Row } from '../api'
import { DataTable } from '../DataTable'
import { CATEGORIES, format, SCENARIOS, type Kind } from '../format'
import { KpiStrip, PageHead, ResultPill, Section, StatusPill, useAction } from '../ui'
import type { MonthOverview, TabProps } from './types'

type Compare = { runs: Row[]; kpis: Row[]; rpm: Row[]; income: Row[] }

// [field, label, shown as %, step]
const POLICY: [string, string, boolean, number][] = [
  ['fund_vnd', 'Monthly fund (VND)', false, 100_000_000],
  ['reserve_ratio', 'Held back for late fraud', true, 1],
  ['floor_ratio', 'Protected creators keep at least', true, 1],
  ['min_videos', 'Videos per month to count as active', false, 1],
  ['edu_multiplier', 'Education rate vs General, at least ×', false, 0.1],
  ['rpm_min_vnd', 'Lowest rate per 1,000 views (VND)', false, 500],
  ['bonus_max_ratio', 'Largest engagement bonus', true, 1],
  ['cr_low_ratio', 'Bonus starts at completion of', true, 5],
  ['cr_high_ratio', 'Full bonus at completion of', true, 5],
  ['topup_tolerance', 'Extra top-up allowed to keep rates steady', true, 1],
]

const KPIS: [string, string, Kind][] = [
  ['budget_accuracy', 'Budget used', 'share'],
  ['floor_violations', 'Protected creators below their floor', 'int'],
  ['merit_share', 'Paid on views (not top-up)', 'share'],
  ['protected_creators', 'Protected creators', 'int'],
  ['creators_paid', 'Creators paid', 'int'],
  ['edu_general_ratio', 'Education rate ÷ General rate', 'num'],
  ['max_rpm_change', 'Largest rate change vs last month', 'share'],
]
const SCENARIO_ORDER = ['DSS_LP', 'B2_UNIFORM', 'B1_KEEP_RPM']
const BAR_COLORS = ['#a9a291', '#1f5c4a', '#a2650f', '#5f7386']

const isBad = (kpi: string, v: number) => (kpi === 'budget_accuracy' && v > 1.005) || (kpi === 'floor_violations' && v > 0)

export function PayoutTab({ month, version, refresh }: TabProps) {
  const { message } = App.useApp()
  const { busy, run } = useAction(refresh, message)
  const [overview, setOverview] = useState<MonthOverview>()
  const [compare, setCompare] = useState<Compare>()
  const [incomeBy, setIncomeBy] = useState<'tier' | 'category'>('tier')
  const [detailRun, setDetailRun] = useState<string>()
  const [creators, setCreators] = useState<Row[]>([])
  const [creator, setCreator] = useState<Row>()
  const [explain, setExplain] = useState<Row[]>([])
  const [form] = Form.useForm()

  useEffect(() => {
    api.get<MonthOverview>(`/api/months/${month}`).then((o) => {
      setOverview(o)
      const policy = o.policies[o.policies.length - 1]
      if (policy) form.setFieldsValue(Object.fromEntries(POLICY.map(([k, , pct]) => [k, Number(policy[k]) * (pct ? 100 : 1)])))
    })
    api.get<Compare>(`/api/months/${month}/compare`).then(setCompare)
  }, [month, version, form])

  // Latest calculated run of each approach.
  const latest = useMemo(() => {
    const byScenario: Record<string, Row> = {}
    for (const r of compare?.runs ?? []) byScenario[String(r.scenario)] = r
    return SCENARIO_ORDER.filter((s) => byScenario[s]).map((s) => byScenario[s])
  }, [compare])
  const recommended = latest.find((r) => r.scenario === 'DSS_LP')

  useEffect(() => { setDetailRun(recommended ? String(recommended.run_id) : undefined) }, [recommended])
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
  const canCalculate = Boolean(snapshot?.dq_passed && policy)

  const openCreator = (row: Row) => {
    setCreator(row)
    api.get(`/api/runs/${detailRun}/creators/${row.creator_id}`).then(setExplain)
  }

  const savePolicy = () => form.validateFields().then((values) => run('Policy saved as a new version', () =>
    api.post('/api/policies', {
      month_key: month,
      ...Object.fromEntries(POLICY.map(([k, , pct]) => [k, values[k] / (pct ? 100 : 1)])),
    })))

  return (
    <>
      <PageHead
        title="Creator payouts"
        lead="Set the payout policy, compare three ways of splitting the fund, and send the recommended split for approval."
        actions={<Button type="primary" size="large" loading={busy} disabled={!canCalculate}
          onClick={() => run('Payouts calculated', () => api.post('/api/runs', {
            snapshot_id: snapshot?.snapshot_id, policy_id: policy?.policy_id, policy_version: policy?.version,
          }))}>Calculate payouts</Button>}
      />
      {!snapshot && <div className="notice" style={{ marginBottom: 20 }}>Prepare the month data first (step 01).</div>}

      {recommended && (
        <KpiStrip items={[
          { label: 'Budget used', value: format(kpi(recommended.run_id, 'budget_accuracy'), 'share'), note: 'Recommended split' },
          { label: 'Protected creators below floor', value: format(kpi(recommended.run_id, 'floor_violations'), 'int'),
            tone: kpi(recommended.run_id, 'floor_violations') > 0 ? 'bad' : 'good', note: `of ${format(kpi(recommended.run_id, 'protected_creators'), 'int')} protected` },
          { label: 'Paid on views', value: format(kpi(recommended.run_id, 'merit_share'), 'share'), note: 'The rest is top-up' },
          { label: 'Status', value: String(recommended.status).charAt(0) + String(recommended.status).slice(1).toLowerCase(),
            tone: recommended.status === 'APPROVED' ? 'good' : undefined, note: String(recommended.run_id) },
        ]} />
      )}

      <div className="grid-2" style={{ marginBottom: 20 }}>
        <Section title="Payout policy" sub={policy ? `Version ${policy.version}` : 'No policy'} extra={<Button onClick={savePolicy} loading={busy}>Save as new version</Button>}>
          <Form form={form} layout="vertical" requiredMark={false}>
            <GridRow gutter={16}>
              {POLICY.map(([key, title, pct, step]) => (
                <Col span={12} key={key}>
                  <Form.Item name={key} label={title} rules={[{ required: true, message: 'Required' }]} style={{ marginBottom: 14 }}>
                    {pct
                      ? <InputNumber style={{ width: '100%' }} step={step} min={0} max={100} addonAfter="%" className="num" />
                      : <InputNumber<number> style={{ width: '100%' }} step={step} min={0} className="num"
                          formatter={(v) => `${v}`.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}
                          parser={(v) => Number(`${v}`.replace(/,/g, ''))} />}
                  </Form.Item>
                </Col>
              ))}
            </GridRow>
          </Form>
        </Section>

        <Section title="Rate per 1,000 views" sub="Last month and each approach, by category (VND)">
          <ResponsiveContainer width="100%" height={360}>
            <BarChart data={rates} barGap={2} margin={{ top: 8, right: 8, left: 8, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="#e1ddd2" />
              <XAxis dataKey="category" tickLine={false} axisLine={{ stroke: '#c9c3b5' }} tick={{ fontSize: 12 }} />
              <YAxis tickLine={false} axisLine={false} tick={{ fontSize: 12, fontFamily: 'IBM Plex Mono' }}
                tickFormatter={(v: number) => v.toLocaleString('en-US')} />
              <Tooltip formatter={(v: number) => `${Math.round(v).toLocaleString('en-US')} VND`} cursor={{ fill: '#f4f2ec' }} />
              <Legend iconType="square" wrapperStyle={{ fontSize: 12 }} />
              {['Last month', ...latest.map((r) => SCENARIOS[String(r.scenario)])].map((name, i) =>
                <Bar key={name} dataKey={name} fill={BAR_COLORS[i % BAR_COLORS.length]} maxBarSize={22} />)}
            </BarChart>
          </ResponsiveContainer>
        </Section>
      </div>

      <Section title="Comparison of approaches" sub="Latest calculation of each approach this month" flush>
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

      <Section title="Calculations this month" flush>
        <DataTable rows={overview?.runs ?? []} columns={[
          'run_id', 'scenario',
          { key: 'solver_status', title: 'Result', render: (r) => <ResultPill result={r.solver_status} /> },
          { key: 'status', title: 'Status', render: (r) => <StatusPill status={r.status} /> },
          'created_by', 'decided_by',
          {
            key: 'actions', title: '', render: (r) => (
              <Space size={4}>
                {r.status === 'DRAFT' && r.solver_status !== 'INFEASIBLE' &&
                  <Button size="small" onClick={() => run('Sent for approval', () => api.post(`/api/runs/${r.run_id}/submit`))}>Send for approval</Button>}
                {r.status === 'SUBMITTED' && <Button size="small" type="primary" onClick={() => run('Approved', () => api.post(`/api/runs/${r.run_id}/approve`))}>Approve</Button>}
                {r.status === 'SUBMITTED' && <Button size="small" danger onClick={() => run('Rejected', () => api.post(`/api/runs/${r.run_id}/reject`))}>Reject</Button>}
                {r.status === 'APPROVED' && <Button size="small" href={`/api/runs/${r.run_id}/export.csv`}>Download payout file</Button>}
              </Space>
            ),
          },
        ]} empty="No calculations yet" />
      </Section>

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

      <Section title="Creator detail" sub="Click a creator to see how the payout was built"
        extra={<Select style={{ width: 280 }} value={detailRun} onChange={setDetailRun} placeholder="Choose a calculation"
          options={(overview?.runs ?? []).filter((r) => r.solver_status !== 'INFEASIBLE').map((r) => ({
            value: String(r.run_id), label: `${SCENARIOS[String(r.scenario)]} · ${r.run_id}` }))} />} flush>
        <DataTable rows={creators} onRowClick={openCreator}
          columns={['creator_id', 'tier_at_start', 'dominant_category_code', 'is_protected', 'payout_prev_vnd', 'payout_gross_vnd', 'change_ratio']} />
      </Section>

      <Drawer width={760} open={Boolean(creator)} onClose={() => setCreator(undefined)}
        title={creator ? `Creator ${creator.creator_id}` : ''}>
        {creator && (
          <>
            <KpiStrip items={[
              { label: 'Payout', value: format(explain[0]?.payout_gross_vnd ?? creator.payout_gross_vnd, 'vndShort') },
              { label: 'Last month', value: format(creator.payout_prev_vnd, 'vndShort') },
              { label: 'Top-up', value: format(explain[0]?.topup_vnd_exact, 'vndShort'), tone: Number(explain[0]?.topup_vnd_exact) > 0 ? 'warn' : undefined },
              { label: 'Fraud correction', value: format(explain[0]?.audit_adjustment_vnd, 'vndShort') },
            ]} />
            <DataTable rows={explain} columns={['category_code', 'gross_qviews', 'invalid_qviews', 'held_qviews',
              'released_qviews', 'completion_ratio', 'engagement_bonus_ratio', 'rpm_vnd', 'merit_vnd_exact']} />
            <p className="note">Earned on views = paid views (after removing invalid traffic) × (1 + engagement bonus) × rate per 1,000 views.</p>
          </>
        )}
      </Drawer>
    </>
  )
}
