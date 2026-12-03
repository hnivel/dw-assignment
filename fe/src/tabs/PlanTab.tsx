import { useEffect, useState } from 'react'
import { App, Button, Form, InputNumber, Select, Space } from 'antd'
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, type Row } from '../api'
import { DataTable } from '../DataTable'
import { format, formValuesToPolicy, monthName, PLAN_TRIAL_KEYS, policyFormValues, SEGMENTS, TIERS, trialOverrides, userName } from '../format'
import { DecisionButtons, KpiStrip, PageHead, PolicyEditor, ResultPill, Section, StatusPill, useAction } from '../ui'
import { SEGMENT_ORDER, type TabProps } from './types'

type Plans = { plans: Row[]; segments: Row[] }
type Outcome = {
  s_new: number; psi: number | null; feasible: boolean; impressions: Record<string, number>
  watch_time: number; forecast_topup: number; change: Record<string, number>
  reference_watch_time?: number; watch_loss?: number; segment?: string; budget_vnd?: number
}
type Trial = Outcome & Row & { s_new_max: number }

const SWEEP_SHARES = Array.from({ length: 26 }, (_, i) => i / 50)
const BUDGET_FACTORS = Array.from({ length: 9 }, (_, i) => 0.8 + i * 0.05)

const bySegment = (a: Row, b: Row) => SEGMENT_ORDER.indexOf(String(a.segment_code)) - SEGMENT_ORDER.indexOf(String(b.segment_code))
const millionHours = (watchTimeMillionSeconds: number) => watchTimeMillionSeconds / 3600
const AXIS_TICK = { fontSize: 12, fill: '#6B6A65' }

function infeasibleReason(plan: Row) {
  if (Number(plan.s_new) > Number(plan.s_new_max))
    return `New creators were asked to get at least ${format(plan.s_new, 'share')} of traffic, but the established tiers' minimum traffic (${tierFloors(plan)}) leaves room for at most ${format(plan.s_new_max, 'share')}.`
  return `Paying for this traffic, at last month's rates adjusted for the change in capacity, would cost more than the ${format(plan.distributable_vnd, 'vndShort')} VND available to distribute. Lower the minimum shares or raise the fund.`
}

function tierFloors(row: Row) {
  return TIERS.map((t) => {
    const share = Number(row[`min_share_${t.toLowerCase()}`])
    return `${SEGMENTS[t]} ${format(row[`psi_${t.toLowerCase()}`], 'share')}${share > 0 ? ` or ${format(share, 'share')} of all traffic` : ''}`
  }).join(', ')
}

function limitReached(segment: Row, plan: Row) {
  const code = String(segment.segment_code)
  const planned = Number(segment.planned_impressions_m)
  if (code === 'NEW')
    return planned <= Number(plan.s_new) * Number(plan.total_impressions_m) + 1e-4 ? 'New-creator minimum' : 'None'
  if (segment.is_at_upper_band) return 'Upper band'
  if (!segment.is_at_lower_band) return 'None'
  const tier = code.toLowerCase()
  const shareFloor = Number(plan[`min_share_${tier}`]) * Number(plan.total_impressions_m)
  return shareFloor > Number(plan[`psi_${tier}`]) * Number(segment.last_impressions_m) ? 'Minimum share' : 'Lower band'
}

function signedThousandths(value: number) {
  const rounded = value.toFixed(3)
  if (Number(rounded) === 0) return '0.000'
  return value > 0 ? `+${rounded}` : `−${rounded.slice(1)}`
}

const sum = (rows: Row[], key: string) => rows.reduce((total, r) => total + Number(r[key]), 0)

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
  const [trial, setTrial] = useState<Trial>()
  // Capacity T override in million impressions for a demonstration; undefined uses the forecast.
  const [capacity, setCapacity] = useState<number>()
  const [forecastTotal, setForecastTotal] = useState<number>()
  const trying = useAction(() => undefined, message)

  useEffect(() => {
    api.get(`/api/policies?month=${month}`).then((list) => {
      setPolicies(list)
      setPolicyVersion((current) => current ?? Number(list[list.length - 1]?.version))
    })
    api.get<Plans>(`/api/exposure/${month}/plans`).then(setPlans)
  }, [month, version])
  useEffect(() => setCapacity(undefined), [month])

  const policy = policies.find((p) => Number(p.version) === policyVersion)
  const planKey = policy && { month_key: month, policy_id: policy.policy_id, policy_version: policy.version, total_impressions_m: capacity }

  useEffect(() => {
    if (!policy) return
    form.setFieldsValue(policyFormValues(policy))
    setTrial(undefined)
    const key = { month_key: month, policy_id: policy.policy_id, policy_version: policy.version, total_impressions_m: capacity }
    api.get(`/api/exposure/${month}/baseline?policy_id=${policy.policy_id}&policy_version=${policy.version}`
      + (capacity ? `&total_impressions_m=${capacity}` : ''))
      .then((rows) => {
        setBaseline(rows.sort(bySegment)); setBaselineError(undefined)
        if (!capacity) setForecastTotal(Number(rows[0]?.total_impressions_m))
        const derivedShare = Number(rows[0]?.s_new)
        api.post<Row[]>('/api/exposure/budget-sweep', { ...key, s_new: derivedShare, factors: BUDGET_FACTORS })
          .then(setBudgetCurve).catch(() => setBudgetCurve([]))
      })
      .catch((error) => { setBaseline([]); setBaselineError(error.message) })
    api.post<Outcome[]>('/api/exposure/sweep', { ...key, s_new_values: SWEEP_SHARES, psi_values: [null] })
      .then(setSweep).catch(() => setSweep([]))
  }, [policy, month, form, capacity])

  // The approver opens on the plan waiting for a decision; everyone else on the approved plan.
  const plan = plans.plans.find((p) => p.plan_id === selectedPlan) ?? plans.plans.find((p) => p.status === 'APPROVED')
    ?? (user === 'approver' ? plans.plans.find((p) => p.status === 'SUBMITTED') : undefined)
    ?? plans.plans[plans.plans.length - 1]
  const planSegments = plans.segments.filter((s) => s.plan_id === plan?.plan_id).sort(bySegment)
  const feasible = plan?.solver_status === 'OPTIMAL'
  const total = Number(baseline[0]?.total_impressions_m)
  const limit = Number(plan?.s_new_max ?? baseline[0]?.s_new_max)
  const lastTotal = baseline.reduce((sum, r) => sum + Number(r.last_impressions_m), 0)
  const lastNewShare = lastTotal ? Number(baseline.find((r) => r.segment_code === 'NEW')?.last_impressions_m) / lastTotal : NaN
  const sNew = Number(baseline[0]?.s_new)
  const newCreators = Number(baseline[0]?.new_creators)
  const planWatch = Number(plan?.watch_time_s) / 1e6 / 3600
  const planPay = sum(planSegments, 'forecast_pay_vnd')
  const planBudget = Number(plan?.distributable_vnd)
  const totalRow: Row = {
    segment_code: 'Total', last_impressions_m: sum(planSegments, 'last_impressions_m'),
    planned_impressions_m: sum(planSegments, 'planned_impressions_m'), forecast_watch_time_s: Number(plan?.watch_time_s),
    forecast_pay_vnd: planPay, forecast_topup_vnd: plan?.forecast_topup_vnd,
  }
  totalRow.change_ratio = Number(totalRow.planned_impressions_m) / Number(totalRow.last_impressions_m) - 1

  const curve = (psi: number | null) => new Map(sweep.filter((o) => o.psi === psi && o.feasible)
    .map((o) => [o.s_new, millionHours(o.watch_time)]))
  const policyCurve = curve(null)
  const chartData = SWEEP_SHARES.map((s) => ({ share: s * 100, policy: policyCurve.get(s) ?? null }))
  const budgetChart = budgetCurve
    .map((r) => ({ budget: Number(r.budget_vnd) / 1e9, watch: r.feasible ? millionHours(Number(r.watch_time)) : null }))
  const infeasibleBudgets = budgetChart.filter((p) => p.watch === null).map((p) => p.budget)
  const lowestFeasibleBudget = Math.min(...budgetChart.filter((p) => p.watch !== null).map((p) => p.budget))
  const currentBudget = budgetCurve.find((r) => Math.abs(Number(r.factor) - 1) < 1e-9)
  const budget = Number(currentBudget?.budget_vnd)
  const reserveIn = budget - Number(policy?.distributable_vnd)

  const savePolicy = () => form.validateFields().then((values) => run('Policy saved as a new version', async () => {
    const saved = await api.post('/api/policies', { month_key: month, ...formValuesToPolicy(values) })
    setPolicyVersion(Number(saved.version))
  }))

  const tryPolicy = () => form.validateFields().then((values) => trying.run('Trial calculated', async () => {
    const result = await api.post<Trial>('/api/trials/plan', { ...planKey, overrides: trialOverrides(values, policy ?? {}, PLAN_TRIAL_KEYS) })
    setTrial({ ...formValuesToPolicy(values), ...result, distributable_vnd: result.budget_vnd })
  }))

  const trialRows: Row[] = trial ? [
    ...(feasible ? [{
      name: `Plan, policy v${plan?.policy_version}`, result: plan?.solver_status, s_new: plan?.s_new, s_new_max: plan?.s_new_max,
      ...Object.fromEntries(planSegments.map((s) => [s.segment_code, s.planned_impressions_m])),
      watch: planWatch, topup: plan?.forecast_topup_vnd,
    }] : []),
    {
      name: 'Trial (not saved)', result: trial.feasible ? 'OPTIMAL' : 'INFEASIBLE', s_new: trial.s_new, s_new_max: trial.s_new_max,
      ...trial.impressions, watch: trial.feasible ? millionHours(trial.watch_time) : null, topup: trial.forecast_topup,
      watch_change: trial.feasible && feasible ? millionHours(trial.watch_time) - planWatch : null,
    },
  ] : []

  const calculate = () => run('Plan calculated', async () => {
    const created = await api.post('/api/exposure/plans', planKey)
    setSelectedPlan(String(created.plan_id))
  })

  const isAnalyst = user === 'analyst' && !status.paid

  return (
    <>
      <PageHead
        title="Plan"
        actions={isAnalyst && (
          <Button type="primary" size="large" loading={busy} disabled={!policy || Boolean(baselineError)} onClick={calculate}>Calculate plan</Button>
        )}
      />
      {status.paid && <div className="notice calm">Month closed: the payout of {monthName(month)} is paid, so no plan or policy can be calculated or saved for it.</div>}
      {status.simulated && <div className="notice calm">{monthName(month)} has already run. The plans below are kept as the record of what was decided.</div>}
      {baselineError && <div className="notice bad">{baselineError}</div>}

      <KpiStrip items={[
        { label: 'Traffic this month', value: format(total, 'million'),
          note: <>
            {capacity ? `Set by hand; forecast ${format(forecastTotal, 'million')}` : 'Impressions forecast for the whole feed'};
            last month {format(lastTotal, 'million')} ({format(total / lastTotal - 1, 'change')})
            {isAnalyst && <Space size={6} style={{ marginTop: 6, display: 'flex' }}>
              <InputNumber size="small" min={1} step={10} precision={1} addonAfter="M" style={{ width: 150 }}
                key={`${month}-${capacity ?? forecastTotal}`} defaultValue={capacity ?? forecastTotal}
                onBlur={(e) => { const v = Number(e.target.value.replace(/,/g, '')); if (v > 0 && v !== total) setCapacity(v) }}
                onPressEnter={(e) => (e.target as HTMLInputElement).blur()} />
              {capacity && <Button size="small" type="link" onClick={() => setCapacity(undefined)}>Use forecast</Button>}
            </Space>}
          </> },
        { label: 'Budget B', value: format(budget, 'vndShort'),
          note: policy && currentBudget && `Fund ${format(policy.fund_vnd, 'vndShort')} × (1 − ${format(policy.reserve_ratio, 'share')} reserve) + ${format(reserveIn, 'vndShort')} reserve carried in` },
        { label: 'Most new creators can get', value: format(limit, 'share'), note: 'Hard limit under the tier floors of the policy' },
        { label: 'Minimum share for new creators', value: format(sNew, 'share'),
          note: `d_min × ${Number.isFinite(newCreators) ? newCreators : '-'} new creators / traffic; last month ${format(lastNewShare, 'share')}` },
        { label: 'Planned watch time', value: feasible ? `${format(planWatch, 'num')} M hours` : '-',
          note: feasible ? `Selected plan, policy v${plan?.policy_version}` : 'No possible plan selected' },
        { label: 'Forecast top-up', value: feasible ? format(plan?.forecast_topup_vnd, 'vndShort') : '-',
          tone: feasible && Number(plan?.forecast_topup_vnd) > 0 ? 'warn' : undefined,
          note: 'Selected plan: protected creators whose pay at the planned traffic falls below their floor, per group below' },
      ]} />

      <Section title="Policy for the month"
        sub={<Space size={8}>Version
          <Select size="small" style={{ width: 90 }} value={policyVersion} onChange={setPolicyVersion}
            options={policies.map((p) => ({ value: Number(p.version), label: `v${p.version}` }))} />
          {policy && <span>by {userName(policy.created_by)}</span>}
        </Space>}
        extra={isAnalyst && <Space>
          <Button onClick={tryPolicy} loading={trying.busy}>Try</Button>
          <Button onClick={savePolicy} loading={busy}>Save as new version</Button>
        </Space>}>
        <PolicyEditor form={form} disabled={!isAnalyst} />
      </Section>

      <Section title="Last month, per creator group" sub="The starting point of the plan" flush>
        <DataTable rows={baseline} columns={[
          'segment_code',
          { key: 'last_impressions_m', title: 'Impressions', kind: 'million' },
          { key: 'watch_s_per_impression', title: 'Watch (s) per impr.', kind: 'num' },
          { key: 'pay_vnd_per_impression', title: 'Pay (VND) per impr.', kind: 'num' },
        ]} />
      </Section>

      <Section title="Plan result"
        sub={plan ? <Space size={8}>
          <Select size="small" style={{ width: 230 }} value={String(plan.plan_id)} onChange={setSelectedPlan}
            options={plans.plans.map((p) => ({ value: String(p.plan_id), label: `Policy v${p.policy_version}, ${format(p.created_at, 'datetime')}` }))} />
          <ResultPill result={plan.solver_status} /> <StatusPill status={plan.status} />
          <span>policy v{String(plan.policy_version)}: new creators at least {format(plan.s_new, 'share')}, established tiers keep at least {tierFloors(plan)}</span>
        </Space> : 'No plan calculated yet'}
        extra={plan && <DecisionButtons kind="plans" item={plan} user={user} run={run} />} flush>
        {plan && !feasible && <div className="notice bad" style={{ margin: '0 16px 16px' }}><b>Not possible.</b> {infeasibleReason(plan)}</div>}
        {plan && feasible && (
          <DataTable rows={[...planSegments, totalRow]} columns={[
            'segment_code',
            { key: 'last_impressions_m', title: 'Last month', kind: 'million' },
            { key: 'planned_impressions_m', title: 'Planned', kind: 'million' },
            { key: 'change_ratio', title: 'Change', kind: 'change' },
            { key: 'limit', title: 'Limit reached', render: (r) => r === totalRow
              ? (planPay >= planBudget * 0.999 ? 'Budget' : 'None')
              : limitReached(r, plan) },
            { key: 'forecast_watch_time_s', title: 'Watch time (M hours)', render: (r) => <span className="num">{(Number(r.forecast_watch_time_s) / 1e6 / 3600).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</span> },
            { key: 'forecast_pay_vnd', title: 'Forecast pay (VND)', render: (r) => <span className="num">{format(r.forecast_pay_vnd, 'vnd')}
              {r === totalRow && <span className="muted"> ({format(planPay / planBudget, 'share')} of B)</span>}</span> },
            { key: 'forecast_topup_vnd', title: 'Forecast top-up', render: (r) => Number(r.forecast_topup_vnd) > 0 ? <span className="pill warn">{format(r.forecast_topup_vnd, 'vndShort')}</span> : <span className="muted">None</span> },
          ]} />
        )}
        {trial && (
          <>
            <div className="notice calm" style={{ margin: 16 }}>Trial (not saved): the plan below uses the unsaved settings of the form. A trial is not stored and cannot be submitted or approved; save the settings as a new version and calculate the plan to make it official.</div>
            {!trial.feasible && <div className="notice bad" style={{ margin: '0 16px 16px' }}><b>Trial not possible.</b> {infeasibleReason(trial)}</div>}
            <DataTable rows={trialRows} columns={[
              { key: 'name', title: '' },
              { key: 'result', title: 'Result', render: (r) => <ResultPill result={r.result} /> },
              { key: 'watch', title: 'Watch time (million hours)', render: (r) => <span className="num">{r.watch == null ? '-' : Number(r.watch).toFixed(3)}</span> },
              { key: 'watch_change', title: 'Difference', render: (r) => <span className="num">{r.watch_change == null ? '' : signedThousandths(Number(r.watch_change))}</span> },
              { key: 'topup', title: 'Forecast top-up (VND)', kind: 'vnd' },
              { key: 's_new', title: 'New creators at least', kind: 'share' },
              { key: 's_new_max', title: 'Most new creators can get', kind: 'share' },
              ...SEGMENT_ORDER.map((s) => ({ key: s, title: SEGMENTS[s], kind: 'million' as const })),
            ]} />
          </>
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
              {infeasibleBudgets.length > 0 && <ReferenceArea x1={budgetChart[0].budget}
                x2={Number.isFinite(lowestFeasibleBudget) ? (Math.max(...infeasibleBudgets) + lowestFeasibleBudget) / 2 : budgetChart[budgetChart.length - 1].budget}
                fill="#B04A3A" fillOpacity={0.08} label={{ value: 'No plan possible', position: 'insideTop', fill: '#B04A3A', fontSize: 12 }} />}
              {currentBudget && <ReferenceLine x={budget / 1e9} stroke="#6B6A65" strokeDasharray="2 4" label={{ value: `Budget ${format(budget, 'vndShort')}`, position: 'insideBottomLeft', fill: '#6B6A65', fontSize: 12 }} />}
              <Line dataKey="watch" stroke="#C96442" strokeWidth={2} dot connectNulls={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
          {infeasibleBudgets.length > 0 && <p className="note">No plan is possible at a budget of {infeasibleBudgets.map((b) => `${b.toFixed(2)} bn`).join(', ')}: the minimum traffic of the policy would cost more than the budget.</p>}
          <p className="note">The slope is the watch time gained per extra VND of budget. A flat part means that more budget adds nothing, because the tier bands or shares bind first.</p>
        </Section>
      </div>

    </>
  )
}
