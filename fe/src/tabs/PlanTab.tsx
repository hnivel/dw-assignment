import { useEffect, useState } from 'react'
import { App, Button, Col, Collapse, Form, InputNumber, Row as GridRow, Select, Space } from 'antd'
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, type Row } from '../api'
import { DataTable } from '../DataTable'
import { CATEGORIES, format, monthName, PAYOUT_RULES, PLAN_POLICY, SEGMENTS, TIER_BAND_COLUMNS, TIER_BANDS, TIERS, type PolicyField } from '../format'
import { DecisionButtons, KpiStrip, PageHead, ResultPill, Section, StatusPill, useAction } from '../ui'
import { SEGMENT_ORDER, type TabProps } from './types'

type Plans = { plans: Row[]; segments: Row[] }
type Outcome = {
  s_new: number; psi: number | null; feasible: boolean; impressions: Record<string, number>
  watch_time: number; forecast_topup: number; change: Record<string, number>
  reference_watch_time?: number; watch_loss?: number; segment?: string; budget_vnd?: number
}

const SWEEP_SHARES = Array.from({ length: 26 }, (_, i) => i / 50)
const BUDGET_FACTORS = Array.from({ length: 9 }, (_, i) => 0.8 + i * 0.05)

const bySegment = (a: Row, b: Row) => SEGMENT_ORDER.indexOf(String(a.segment_code)) - SEGMENT_ORDER.indexOf(String(b.segment_code))
const millionHours = (watchTimeMillionSeconds: number) => watchTimeMillionSeconds / 3600
const AXIS_TICK = { fontSize: 12, fill: '#6B6A65' }

function infeasibleReason(plan: Row) {
  if (Number(plan.s_new) > Number(plan.s_new_max))
    return `New creators were asked to get at least ${format(plan.s_new, 'share')} of traffic, but the established tiers' minimum traffic (${tierFloors(plan)}) leaves room for at most ${format(plan.s_new_max, 'share')}.`
  return `Paying for this traffic at last month's rates would cost more than the ${format(plan.distributable_vnd, 'vndShort')} VND available to distribute. Lower the minimum shares or raise the fund.`
}

function tierFloors(row: Row) {
  return TIERS.map((t) => {
    const share = Number(row[`min_share_${t.toLowerCase()}`])
    return `${SEGMENTS[t]} ${format(row[`psi_${t.toLowerCase()}`], 'share')}${share > 0 ? ` or ${format(share, 'share')} of all traffic` : ''}`
  }).join(', ')
}

function TierBandInputs() {
  return (
    <table className="band-table">
      <thead><tr><th />{TIER_BAND_COLUMNS.map((c) => <th key={c.prefix}>{c.title}</th>)}</tr></thead>
      <tbody>
        {TIERS.map((t) => (
          <tr key={t}>
            <td>{SEGMENTS[t]}</td>
            {TIER_BAND_COLUMNS.map((c) => (
              <td key={c.prefix}>
                <Form.Item name={`${c.prefix}_${t.toLowerCase()}`} rules={[{ required: true, message: 'Required' }]} style={{ marginBottom: 8 }}>
                  <InputNumber style={{ width: '100%' }} step={c.step} min={c.min ?? 0} max={c.max ?? 100} addonAfter="%" className="num" />
                </Form.Item>
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function PolicyInputs({ fields }: { fields: PolicyField[] }) {
  return (
    <GridRow gutter={16}>
      {fields.map((f) => (
        <Col span={12} key={f.key}>
          <Form.Item name={f.key} label={f.title} rules={[{ required: true, message: 'Required' }]} style={{ marginBottom: 14 }}>
            {f.percent
              ? <InputNumber style={{ width: '100%' }} step={f.step} min={f.min ?? 0} max={f.max ?? 100} addonAfter="%" className="num" />
              : <InputNumber<number> style={{ width: '100%' }} step={f.step} min={0} className="num"
                  formatter={(v) => `${v}`.replace(/\B(?=(\d{3})+(?!\d))/g, ',')} parser={(v) => Number(`${v}`.replace(/,/g, ''))} />}
          </Form.Item>
        </Col>
      ))}
    </GridRow>
  )
}

const CATEGORY_OPTIONS = Object.entries(CATEGORIES).map(([value, label]) => ({ value, label }))

function CategoryRuleInputs() {
  return (
    <Form.List name="category_rules">
      {(fields, { add, remove }) => (
        <>
          <div className="sub" style={{ marginBottom: 8 }}>The rate of a category is kept at least a multiple of another category's rate. Leave empty for no priority.</div>
          {fields.map((field) => (
            <Space key={field.key} align="baseline" wrap style={{ marginBottom: 8 }}>
              <Form.Item name={[field.name, 'category']} rules={[{ required: true, message: 'Required' }]} style={{ marginBottom: 0 }}>
                <Select options={CATEGORY_OPTIONS} style={{ width: 150 }} />
              </Form.Item>
              <span>at least</span>
              <Form.Item name={[field.name, 'ratio']} rules={[{ required: true, message: 'Required' }]} style={{ marginBottom: 0 }}>
                <InputNumber min={0.01} step={0.1} style={{ width: 90 }} addonAfter="×" className="num" />
              </Form.Item>
              <Form.Item name={[field.name, 'reference']} rules={[{ required: true, message: 'Required' },
                ({ getFieldValue }) => ({ validator: (_, v) => v && v === getFieldValue(['category_rules', field.name, 'category'])
                  ? Promise.reject(new Error('Choose another category')) : Promise.resolve() })]} style={{ marginBottom: 0 }}>
                <Select options={CATEGORY_OPTIONS} style={{ width: 150 }} />
              </Form.Item>
              <Button type="link" onClick={() => remove(field.name)}>Remove</Button>
            </Space>
          ))}
          <Button type="dashed" onClick={() => add({ category: 'TECH', reference: 'GENERAL', ratio: 1.1 })}>+ Add priority rule</Button>
        </>
      )}
    </Form.List>
  )
}

export function PlanTab({ month, version, refresh, user, status }: TabProps) {
  const { message } = App.useApp()
  const { busy, run } = useAction(refresh, message)
  const [form] = Form.useForm()
  const [policies, setPolicies] = useState<Row[]>([])
  const [policyVersion, setPolicyVersion] = useState<number>()
  const [baseline, setBaseline] = useState<Row[]>([])
  const [baselineError, setBaselineError] = useState<string>()
  const [plans, setPlans] = useState<Plans>({ plans: [], segments: [] })
  const [selectedPlan, setSelectedPlan] = useState<string>()
  const [sweep, setSweep] = useState<Outcome[]>([])
  const [budgetCurve, setBudgetCurve] = useState<Row[]>([])

  useEffect(() => {
    api.get(`/api/policies?month=${month}`).then((list) => {
      setPolicies(list)
      setPolicyVersion((current) => current ?? Number(list[list.length - 1]?.version))
    })
    api.get<Plans>(`/api/exposure/${month}/plans`).then(setPlans)
  }, [month, version])

  const policy = policies.find((p) => Number(p.version) === policyVersion)
  const planKey = policy && { month_key: month, policy_id: policy.policy_id, policy_version: policy.version }

  useEffect(() => {
    if (!policy) return
    const toForm = (f: PolicyField) => [f.key, Number(policy[f.key]) * (f.percent ? 100 : 1)]
    form.setFieldsValue(Object.fromEntries([...PLAN_POLICY, ...TIER_BANDS, ...PAYOUT_RULES].map(toForm)))
    form.setFieldValue('category_rules', policy.category_rules ?? [])
    const key = { month_key: month, policy_id: policy.policy_id, policy_version: policy.version }
    api.get(`/api/exposure/${month}/baseline?policy_id=${policy.policy_id}&policy_version=${policy.version}`)
      .then((rows) => {
        setBaseline(rows.sort(bySegment)); setBaselineError(undefined)
        const derivedShare = Number(rows[0]?.s_new)
        api.post<Row[]>('/api/exposure/budget-sweep', { ...key, s_new: derivedShare, factors: BUDGET_FACTORS })
          .then(setBudgetCurve).catch(() => setBudgetCurve([]))
      })
      .catch((error) => { setBaseline([]); setBaselineError(error.message) })
    api.post<Outcome[]>('/api/exposure/sweep', { ...key, s_new_values: SWEEP_SHARES, psi_values: [null] })
      .then(setSweep).catch(() => setSweep([]))
  }, [policy, month, form])

  const plan = plans.plans.find((p) => p.plan_id === selectedPlan) ?? plans.plans[plans.plans.length - 1]
  const planSegments = plans.segments.filter((s) => s.plan_id === plan?.plan_id).sort(bySegment)
  const feasible = plan?.solver_status === 'OPTIMAL'
  const total = Number(baseline[0]?.total_impressions_m)
  const limit = Number(baseline[0]?.s_new_max)
  const lastTotal = baseline.reduce((sum, r) => sum + Number(r.last_impressions_m), 0)
  const lastNewShare = lastTotal ? Number(baseline.find((r) => r.segment_code === 'NEW')?.last_impressions_m) / lastTotal : NaN
  const sNew = Number(baseline[0]?.s_new)
  const newCreators = Number(baseline[0]?.new_creators)


  const curve = (psi: number | null) => new Map(sweep.filter((o) => o.psi === psi && o.feasible)
    .map((o) => [o.s_new, millionHours(o.watch_time)]))
  const policyCurve = curve(null)
  const chartData = SWEEP_SHARES.map((s) => ({ share: s * 100, policy: policyCurve.get(s) ?? null }))
  const budgetChart = budgetCurve.filter((r) => r.feasible)
    .map((r) => ({ budget: Number(r.budget_vnd) / 1e9, watch: millionHours(Number(r.watch_time)) }))
  const currentBudget = budgetCurve.find((r) => Math.abs(Number(r.factor) - 1) < 1e-9)

  const savePolicy = () => form.validateFields().then((values) => run('Policy saved as a new version', async () => {
    const saved = await api.post('/api/policies', {
      month_key: month,
      ...Object.fromEntries([...PLAN_POLICY, ...TIER_BANDS, ...PAYOUT_RULES].map((f) => [f.key, values[f.key] / (f.percent ? 100 : 1)])),
      category_rules: values.category_rules ?? [],
    })
    setPolicyVersion(Number(saved.version))
  }))

  const calculate = () => run('Plan calculated', async () => {
    const created = await api.post('/api/exposure/plans', planKey)
    setSelectedPlan(String(created.plan_id))
  })

  const isAnalyst = user === 'analyst'

  return (
    <>
      <PageHead
        title="Plan"
        actions={isAnalyst && (
          <Button type="primary" size="large" loading={busy} disabled={!policy || Boolean(baselineError)} onClick={calculate}>Calculate plan</Button>
        )}
      />
      {status.simulated && <div className="notice calm">{monthName(month)} has already run. The plans below are kept as the record of what was decided.</div>}
      {baselineError && <div className="notice bad">{baselineError}</div>}

      <KpiStrip items={[
        { label: 'Traffic this month', value: format(total, 'million'), note: 'Impressions forecast for the whole feed' },
        { label: 'Most new creators can get', value: format(limit, 'share'), note: 'Hard limit under the tier floors of the policy' },
        { label: 'Minimum share for new creators', value: format(sNew, 'share'),
          note: `d_min × ${Number.isFinite(newCreators) ? newCreators : '-'} new creators / traffic; last month ${format(lastNewShare, 'share')}` },
        { label: 'Forecast top-up', value: feasible ? format(plan?.forecast_topup_vnd, 'vndShort') : '-',
          tone: feasible && Number(plan?.forecast_topup_vnd) > 0 ? 'warn' : undefined, note: 'For protected creators, current plan' },
      ]} />

      <div className="grid-2">
        <Section title="Policy for the month"
          sub={<Space size={8}>Version
            <Select size="small" style={{ width: 90 }} value={policyVersion} onChange={setPolicyVersion}
              options={policies.map((p) => ({ value: Number(p.version), label: `v${p.version}` }))} />
            {policy && <span>by {String(policy.created_by)}</span>}
          </Space>}
          extra={isAnalyst && <Button onClick={savePolicy} loading={busy}>Save as new version</Button>}>
          <Form form={form} layout="vertical" requiredMark={false} disabled={!isAnalyst}>
            <PolicyInputs fields={PLAN_POLICY} />
            <TierBandInputs />
            <Collapse ghost size="small" items={[
              { key: 'priorities', label: 'Category priorities', children: <CategoryRuleInputs /> },
              { key: 'rules', label: 'Payout rules', children: <PolicyInputs fields={PAYOUT_RULES} /> },
            ]} />
          </Form>
        </Section>

        <Section title="Last month, per creator group" sub="The starting point of the plan" flush>
          <DataTable rows={baseline} columns={[
            'segment_code',
            { key: 'last_impressions_m', title: 'Impressions', kind: 'million' },
            { key: 'watch_s_per_impression', title: 'Watch (s) per impr.', kind: 'num' },
            { key: 'pay_vnd_per_impression', title: 'Pay (VND) per impr.', kind: 'num' },
          ]} />
        </Section>
      </div>

      <Section title="Plan result"
        sub={plan ? <Space size={8}>
          <Select size="small" style={{ width: 230 }} value={String(plan.plan_id)} onChange={setSelectedPlan}
            options={plans.plans.map((p) => ({ value: String(p.plan_id), label: `Policy v${p.policy_version}, ${format(p.created_at, 'datetime')}` }))} />
          <ResultPill result={plan.solver_status} /> <StatusPill status={plan.status} />
          <span>policy v{String(plan.policy_version)}: new creators at least {format(plan.s_new, 'share')}, established tiers keep at least {tierFloors(plan)}</span>
        </Space> : 'No plan calculated yet'}
        extra={plan && <DecisionButtons kind="plans" item={plan} user={user} run={run} />} flush>
        {plan && !feasible && <div className="notice bad" style={{ margin: '0 16px 16px' }}><b>Not possible.</b> {infeasibleReason(plan)}</div>}
        {feasible && (
          <DataTable rows={planSegments} columns={[
            'segment_code',
            { key: 'last_impressions_m', title: 'Last month', kind: 'million' },
            { key: 'planned_impressions_m', title: 'Planned', kind: 'million' },
            { key: 'change_ratio', title: 'Change', kind: 'change' },
            { key: 'forecast_pay_vnd', title: 'Forecast pay (VND)', kind: 'vnd' },
            { key: 'topup_risk', title: 'Top-up risk', render: (r) => r.topup_risk ? <span className="pill warn">{format(r.forecast_topup_vnd, 'vndShort')}</span> : <span className="muted">None</span> },
          ]} />
        )}
      </Section>

      <div className="grid-even">
        <Section title="Watch time against the new-creator share" sub={`Each point is a full plan at this policy. Beyond the limit no plan is possible.`}>
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={chartData} margin={{ top: 16, right: 16, left: 0, bottom: 4 }}>
              <CartesianGrid vertical={false} stroke="#F0EEE6" />
              <XAxis dataKey="share" type="number" domain={[0, 50]} unit="%" tickLine={false} tick={AXIS_TICK} axisLine={{ stroke: '#DEDCD1' }} />
              <YAxis domain={['auto', 'auto']} tickLine={false} axisLine={false} width={56} tick={AXIS_TICK}
                tickFormatter={(v: number) => v.toLocaleString('en-US', { maximumFractionDigits: 1 })} />
              <Tooltip formatter={(v: number) => [`${v.toFixed(2)} million hours`, 'Watch time']} labelFormatter={(v) => `New creators at least ${v}%`} />
              {Number.isFinite(limit) && <ReferenceLine x={limit * 100} stroke="#B04A3A" strokeDasharray="4 4" label={{ value: 'Limit', position: 'insideTopRight', fill: '#B04A3A', fontSize: 12 }} />}
              {Number.isFinite(sNew) && <ReferenceLine x={sNew * 100} stroke="#6B6A65" strokeDasharray="2 4" label={{ value: 'Policy', position: 'insideTopLeft', fill: '#6B6A65', fontSize: 12 }} />}
              <Line dataKey="policy" stroke="#C96442" strokeWidth={2} dot={false} connectNulls={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
          <p className="note">Watch time in million hours. The flat part is where the new-creator minimum does not bind.</p>
        </Section>

        <Section title="Watch time against the budget" sub="Each point is a full plan at this policy with the budget scaled from 80% to 120%">
          <ResponsiveContainer width="100%" height={260}>
            <LineChart data={budgetChart} margin={{ top: 16, right: 16, left: 0, bottom: 4 }}>
              <CartesianGrid vertical={false} stroke="#F0EEE6" />
              <XAxis dataKey="budget" type="number" domain={['dataMin', 'dataMax']} unit=" bn" tickLine={false} tick={AXIS_TICK} axisLine={{ stroke: '#DEDCD1' }}
                tickFormatter={(v: number) => v.toFixed(1)} />
              <YAxis domain={['auto', 'auto']} tickLine={false} axisLine={false} width={56} tick={AXIS_TICK}
                tickFormatter={(v: number) => v.toLocaleString('en-US', { maximumFractionDigits: 1 })} />
              <Tooltip formatter={(v: number) => [`${v.toFixed(2)} million hours`, 'Watch time']} labelFormatter={(v: number) => `Budget ${v.toFixed(2)} bn VND`} />
              {currentBudget && <ReferenceLine x={Number(currentBudget.budget_vnd) / 1e9} stroke="#6B6A65" strokeDasharray="2 4" label={{ value: 'Budget', position: 'insideTopLeft', fill: '#6B6A65', fontSize: 12 }} />}
              <Line dataKey="watch" stroke="#C96442" strokeWidth={2} dot isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
          <p className="note">The slope is the watch time gained per extra VND of budget. A flat part means that more budget adds nothing, because the tier bands or shares bind first.</p>
        </Section>
      </div>

    </>
  )
}
