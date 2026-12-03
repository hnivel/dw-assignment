import { useEffect, useMemo, useState } from 'react'
import { App, Button, Drawer, Form, Input, InputNumber, Segmented, Select, Space } from 'antd'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, type Row } from '../api'
import { DataTable } from '../DataTable'
import { CATEGORIES, format, formValuesToPolicy, PAY_TRIAL_KEYS, policyFormValues, SCENARIOS, trialOverrides, userName, type Kind, CHECK_LABELS } from '../format'
import { DecisionButtons, KpiStrip, PageHead, PolicyEditor, ResultPill, Section, StatusPill, useAction } from '../ui'
import type { MonthOverview, TabProps } from './types'

type Compare = { kpis: Row[]; rpm: Row[]; income: Row[] }
type Reproduction = { matches: boolean; creators: number; max_diff_vnd: number }
type SeekAnswer = { topup_vnd: number; max_rate_cut: number; floor_ratio?: number; current_floor_ratio?: number
  budget_vnd?: number; current_budget_vnd?: number; limit?: number }
type Trial = { solver_status: string | null; budget_vnd: number; error: string | null; kpis: Record<string, number> | null
  rates: { category: string; last_month_rpm: number; trial_rpm: number }[] }

const KPIS: [string, string, Kind][] = [
  ['budget_accuracy', 'Budget used', 'share'],
  ['floor_violations', 'Protected creators below their floor', 'int'],
  ['merit_share', 'Share paid on views (not top-up)', 'share'],
  ['total_topup_vnd', 'Total top-up (VND)', 'vnd'],
  ['creators_topped_up', 'Creators topped up', 'int'],
  ['max_rate_cut', 'Largest rate cut vs last month', 'share'],
  ['max_rate_rise', 'Largest rate rise vs last month', 'share'],
  ['protected_creators', 'Protected creators', 'int'],
  ['creators_paid', 'Creators paid', 'int'],
  ['category_rules_broken', 'Category priority rules broken', 'int'],
]
const SCENARIO_ORDER = ['DSS_LP', 'B2_UNIFORM', 'B1_KEEP_RPM']
const TRIAL = 'Trial (not saved)'
const BAR_COLORS = ['#CFCBBE', '#C96442', '#8A8880', '#5E6E7A', '#3D7A6B']
const AXIS_TICK = { fontSize: 12, fill: '#6B6A65' }

const TOPUP_REASONS: Record<string, string> = { FLOOR_T1: 'Kept at the floor' }

// Rounded down so that any top-up keeps the share below 100%.
const showKpi = (key: string, value: unknown, kind: Kind) => key === 'merit_share' && value != null && !Number.isNaN(Number(value))
  ? `${(Math.floor(Number(value) * 10000) / 100).toFixed(2)}%` : format(value, kind)

const isBad = (kpi: string, v: number) => (kpi === 'budget_accuracy' && v > 1.005)
  || ((kpi === 'floor_violations' || kpi === 'category_rules_broken') && v > 0)

// The runs of one calculation are inserted in one transaction, so they share created_at.
function groupCalculations(runs: Row[]) {
  const groups = new Map<string, Row[]>()
  for (const r of runs) {
    const key = `${r.snapshot_id} ${r.policy_id} ${r.policy_version} ${r.created_at}`
    groups.set(key, [...(groups.get(key) ?? []), r])
  }
  return [...groups.values()].map((group) => SCENARIO_ORDER.flatMap((s) => group.filter((r) => r.scenario === s)))
}
const hasStatus = (calculation: Row[], ...statuses: string[]) => calculation.some((r) => statuses.includes(String(r.status)))

export function PayoutTab({ month, version, refresh, user, status }: TabProps) {
  const { message } = App.useApp()
  const { busy, run } = useAction(refresh, message)
  const [overview, setOverview] = useState<MonthOverview>()
  const [compare, setCompare] = useState<Compare>()
  const [incomeBy, setIncomeBy] = useState<'tier' | 'category'>('tier')
  const [detailRun, setDetailRun] = useState<string>()
  const [creators, setCreators] = useState<Row[]>([])
  const [creator, setCreator] = useState<Row>()
  const [explain, setExplain] = useState<Row[]>([])
  const [search, setSearch] = useState('')
  const [reproduced, setReproduced] = useState<Record<string, Reproduction>>({})
  const seekFloor = useAction(() => undefined, message)
  const seekFund = useAction(() => undefined, message)
  const [topupLimit, setTopupLimit] = useState(50)
  const [floorAnswer, setFloorAnswer] = useState<SeekAnswer | null>()
  const [cutLimit, setCutLimit] = useState(15)
  const [fundAnswer, setFundAnswer] = useState<SeekAnswer | null>()
  const [form] = Form.useForm()
  const [trial, setTrial] = useState<Trial>()
  const trying = useAction(() => undefined, message)
  const [selectedRun, setSelectedRun] = useState<string>()
  const [pickedVersion, setPickedVersion] = useState<number>()
  const isAnalyst = user === 'analyst'
  const closed = status.paid
  const canChange = isAnalyst && !closed

  useEffect(() => {
    api.get<MonthOverview>(`/api/months/${month}/overview`).then(setOverview)
    api.get<Compare>(`/api/months/${month}/compare`).then(setCompare)
  }, [month, version])

  const calculations = useMemo(() => groupCalculations(overview?.runs ?? []), [overview])
  // The approver opens on the calculation waiting for a decision; everyone else on the approved one.
  const calculation = calculations.find((c) => c.some((r) => r.run_id === selectedRun))
    ?? calculations.find((c) => hasStatus(c, 'APPROVED', 'PAID'))
    ?? (user === 'approver' ? calculations.find((c) => hasStatus(c, 'SUBMITTED')) : undefined)
    ?? calculations[calculations.length - 1]
  const latest = (calculation ?? []).filter((r) => r.solver_status !== 'INFEASIBLE')
  const recommended = latest.find((r) => r.scenario === 'DSS_LP')

  useEffect(() => { setDetailRun(recommended ? String(recommended.run_id) : undefined) }, [recommended?.run_id])
  useEffect(() => setPickedVersion(undefined), [calculation?.[0]?.run_id])
  useEffect(() => { setFloorAnswer(undefined); setFundAnswer(undefined); setTrial(undefined) }, [recommended?.run_id])

  const askFloor = () => seekFloor.run('Answer ready', async () => {
    setFloorAnswer(await api.post<SeekAnswer | null>(`/api/runs/${recommended?.run_id}/seek-floor`, { max_topup_vnd: topupLimit * 1e6 }))
  })
  const askFund = () => seekFund.run('Answer ready', async () => {
    const answer = await api.post<SeekAnswer | null>(`/api/runs/${recommended?.run_id}/seek-fund`, { max_rate_cut: cutLimit / 100 })
    setFundAnswer(answer && { ...answer, limit: cutLimit / 100 })
  })
  const effects = (a: SeekAnswer) => `Top-up ${format(a.topup_vnd, 'vndShort')} VND; largest rate cut ${format(a.max_rate_cut, 'share')}.`
  useEffect(() => {
    if (detailRun) api.get(`/api/runs/${detailRun}/creators?limit=100000`).then(setCreators)
  }, [detailRun])

  const kpi = (runId: unknown, name: string) =>
    Number(compare?.kpis.find((k) => k.run_id === runId && k.kpi_name === name)?.value ?? NaN)

  const comparison = KPIS.map(([key, title, kind]) => Object.fromEntries([
    ['kpi', title], ...latest.map((r) => [String(r.run_id), { value: kpi(r.run_id, key), kind, key }]),
    [TRIAL, { value: trial?.kpis?.[key], kind, key }],
  ]))
  const runColumns = latest.map((r) => ({ key: String(r.run_id), title: SCENARIOS[String(r.scenario)] }))
  const comparisonColumns = trial?.kpis
    ? [...runColumns.slice(0, 1), { key: TRIAL, title: TRIAL }, ...runColumns.slice(1)]
    : runColumns

  const rates = Object.keys(CATEGORIES).map((c) => {
    const row: Row = { category: CATEGORIES[c] }
    for (const r of latest) {
      const rate = compare?.rpm.find((x) => x.run_id === r.run_id && x.category_code === c)
      if (rate) { row['Last month'] = Number(rate.rpm_prev_vnd); row[SCENARIOS[String(r.scenario)]] = Number(rate.rpm_vnd) }
    }
    const tried = trial?.kpis && trial.rates.find((x) => x.category === c)
    if (tried) { row['Last month'] = tried.last_month_rpm; row[TRIAL] = tried.trial_rpm }
    return row
  })

  const views = Object.keys(CATEGORIES).map((c) => {
    const r = compare?.rpm.find((x) => x.run_id === (recommended ?? latest[0])?.run_id && x.category_code === c)
    const now = Number(r?.weighted_qviews_k ?? NaN) * 1000
    const prev = Number(r?.weighted_qviews_prev_k) * 1000 || NaN
    return { category_code: c, now, prev, change: now / prev - 1 }
  })
  const searched = search.trim().toUpperCase()
  const shownCreators = searched ? creators.filter((c) => String(c.creator_id).toUpperCase().includes(searched)) : creators

  const income = (compare?.income ?? [])
    .filter((r) => latest.some((l) => l.run_id === r.run_id))
    .filter((r) => (incomeBy === 'tier' ? r.tier_at_start : r.dominant_category_code))
    .map((r) => ({ ...r, approach: SCENARIOS[String(latest.find((l) => l.run_id === r.run_id)?.scenario)] }))

  const snapshot = overview?.snapshots[overview.snapshots.length - 1]
  const newest = overview?.policies[overview.policies.length - 1]
  const shown = recommended ?? latest[0]
  const calculationVersion = calculation && Number(calculation[0].policy_version)
  const policyVersion = pickedVersion ?? calculationVersion ?? Number(newest?.version)
  const policy = overview?.policies.find((p) => Number(p.version) === policyVersion)
  const paidRun = overview?.runs.find((r) => r.status === 'PAID')
  const failedChecks = ((snapshot?.dq_report as Row[] | undefined) ?? []).filter((c) => c.status === 'FAIL').map((c) => CHECK_LABELS[String(c.check_id)] ?? String(c.check_name))
  const detail = overview?.runs.find((r) => r.run_id === detailRun)
  const detailPolicy = overview?.policies.find((p) => p.policy_id === detail?.policy_id && Number(p.version) === Number(detail?.policy_version))

  const resetForm = () => {
    if (!policy) return
    form.setFieldsValue(policyFormValues(policy))
    setTrial(undefined)
  }
  useEffect(resetForm, [policy?.policy_id, policy?.version])

  const tryPolicy = () => form.validateFields().then((values) => trying.run('Trial calculated', async () => {
    setTrial(await api.post<Trial>('/api/trials/pay', {
      snapshot_id: shown?.snapshot_id ?? snapshot?.snapshot_id, policy_id: policy?.policy_id, policy_version: policy?.version,
      overrides: trialOverrides(values, policy ?? {}, PAY_TRIAL_KEYS),
    }))
  }))

  const tryValue = (field: string, value: number) => { form.setFieldValue(field, value); tryPolicy() }
  // Budget B = fund x (1 - reserve) + reserve carried in, so the fund that gives B is (B - carried in) / (1 - reserve).
  const fundFor = (budget: number) =>
    Math.ceil((budget - Number(recommended?.reserve_in_vnd ?? 0)) / (1 - form.getFieldValue('reserve_ratio') / 100))

  const savePolicy = () => form.validateFields().then((values) => run('Policy saved as a new version', async () => {
    const saved = await api.post('/api/policies', { month_key: month, ...formValuesToPolicy(values) })
    setPickedVersion(Number(saved.version))
  }))

  const calculate = () => run('Payouts calculated', async () => {
    const created = await api.post<{ run_ids: string[] }>('/api/runs', {
      snapshot_id: snapshot?.snapshot_id, policy_id: policy?.policy_id, policy_version: policy?.version,
    })
    setSelectedRun(created.run_ids[0])
  })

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
  const explainRows = explain.map((r) => ({ ...r, paid_views: Number(r.net_qviews_k) * 1000, weighted_views: Number(r.weighted_qviews_k) * 1000 }))

  return (
    <>
      <PageHead
        title="Payouts"
        actions={user === 'analyst' && (
          <Button type="primary" size="large" loading={busy} disabled={!snapshot || !policy || closed} onClick={calculate}>Calculate payouts</Button>
        )}
      />
      {!snapshot && <div className="notice">Freeze the month data first (Pay, Month data).</div>}
      {closed && <div className="notice calm">Month closed: paid on {format(paidRun?.paid_at, 'datetime')} by {userName(paidRun?.paid_by)}. Payouts, trials and policy changes are no longer possible for this month.</div>}
      {snapshot && !snapshot.dq_passed && <div className="notice bad">The frozen month failed the quality gate{failedChecks.length ? ` (failed: ${failedChecks.join('; ')})` : ''}. Payouts can be calculated for review but not approved.</div>}

      {recommended && (
        <KpiStrip items={[
          { label: 'Budget used', value: format(kpi(recommended.run_id, 'budget_accuracy'), 'share'), note: 'Recommended split' },
          { label: 'Protected creators below floor', value: format(kpi(recommended.run_id, 'floor_violations'), 'int'),
            tone: kpi(recommended.run_id, 'floor_violations') > 0 ? 'bad' : 'good', note: `of ${format(kpi(recommended.run_id, 'protected_creators'), 'int')} protected` },
          { label: 'Paid on views', value: showKpi('merit_share', kpi(recommended.run_id, 'merit_share'), 'share'),
            note: `Top-up ${format(kpi(recommended.run_id, 'total_topup_vnd'), 'vndShort')} VND to ${format(kpi(recommended.run_id, 'creators_topped_up'), 'int')} creators` },
          { label: 'Status', value: format(recommended.status, 'status'), tone: ['APPROVED', 'PAID'].includes(String(recommended.status)) ? 'good' : undefined,
            note: recommended.status === 'PAID' ? 'Creators have been paid' : 'Recommended split' },
        ]} />
      )}

      <Section title="Policy for the month"
        sub={policy ? <Space size={8} wrap>Version
          <Select size="small" style={{ width: 90 }} value={policyVersion} onChange={setPickedVersion}
            options={overview?.policies.map((p) => ({ value: Number(p.version), label: `v${p.version}` }))} />
          <span>by {userName(policy.created_by)}{policyVersion === calculationVersion && ', used by the selected calculation'}</span>
        </Space> : 'No policy for this month'}
        extra={isAnalyst && policy && <Space>
          <Button onClick={tryPolicy} loading={trying.busy} disabled={(!shown && !snapshot) || closed}>Try</Button>
          <Button onClick={resetForm}>Reset</Button>
          <Button onClick={savePolicy} loading={busy} disabled={closed}>Save as new version</Button>
        </Space>}>
        {calculation && newest && Number(newest.version) > Number(calculationVersion) && (
          <div className="notice">Policy version {String(newest.version)} is newer than version {calculationVersion}, which the selected calculation uses. {policyVersion === Number(newest.version) ? 'Calculate' : 'Select it above and calculate'} payouts to apply it.</div>
        )}
        <PolicyEditor form={form} disabled={!canChange} />
        {trial?.error && <div className="notice bad" style={{ marginTop: 16, marginBottom: 0 }}>{TRIAL}: {trial.error}</div>}
        {trial?.kpis && <div className="notice calm" style={{ marginTop: 16, marginBottom: 0 }}>
          {TRIAL}: budget {format(trial.budget_vnd, 'vndShort')} VND, total top-up {format(trial.kpis.total_topup_vnd, 'vndShort')} VND, largest rate cut {format(trial.kpis.max_rate_cut, 'share')}. The trial appears in the comparison and the rate chart below. A trial is not stored and cannot be submitted, approved, exported or paid; save the settings as a new policy version and calculate payouts to make it official.
        </div>}
      </Section>

      <Section title="The three approaches"
        sub={calculation ? <Space size={8} wrap>
          <Select size="small" style={{ width: 440 }} value={String(calculation[0].run_id)} onChange={setSelectedRun}
            options={calculations.map((c) => ({ value: String(c[0].run_id),
              label: `Policy v${c[0].policy_version}, snapshot ${c[0].snapshot_id}, ${format(c[0].created_at, 'datetime')}` }))} />
          <span>One calculation pays the month with each approach on the same snapshot and policy version</span>
        </Space> : 'No payouts calculated yet'} flush>
        <DataTable rows={calculation ?? []} empty="No payouts calculated yet" columns={[
          { key: 'scenario', title: 'Approach', render: (r) => <span className={r.scenario === 'DSS_LP' ? 'recommended' : undefined}>{format(r.scenario, 'scenario')}</span> },
          { key: 'solver_status', title: 'Result', render: (r) => <ResultPill result={r.solver_status} /> },
          { key: 'status', title: 'Status', render: (r) => <StatusPill status={r.status} /> },
          {
            key: 'actions', title: '', render: (r) => (
              <Space size={6} wrap>
                {!closed && <DecisionButtons kind="runs" item={r} user={user} run={run} />}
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
                ? <span className="cell-good">Reproduced exactly ({format(result.creators, 'int')} creators in the snapshot)</span>
                : <span className="cell-bad">Differs by up to {format(result.max_diff_vnd, 'vnd')} VND</span>
            },
          },
        ]} />
      </Section>

      <Section title="Comparison" sub="Red marks a broken rule: over budget or a protected creator below the floor" flush>
          <DataTable rows={comparison} columns={[
            { key: 'kpi', title: '' },
            ...comparisonColumns.map((c) => ({
              key: c.key, title: c.title, kind: 'num' as Kind,
              render: (row: Row) => {
                const cell = row[c.key] as { value: number; kind: Kind; key: string }
                return <span className={`num ${isBad(cell.key, cell.value) ? 'cell-bad' : ''}`}>{showKpi(cell.key, cell.value, cell.kind)}</span>
              },
            })),
          ]} empty="No payouts calculated yet" />
      </Section>

      <div className="grid-even">
        <Section title="Rate per 1,000 views" sub="Last month and each approach, by category (VND)">
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={rates} barGap={2} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="#F0EEE6" />
              <XAxis dataKey="category" tickLine={false} axisLine={{ stroke: '#DEDCD1' }} tick={AXIS_TICK} />
              <YAxis tickLine={false} axisLine={false} tick={AXIS_TICK} tickFormatter={(v: number) => v.toLocaleString('en-US')} />
              <Tooltip formatter={(v: number) => `${Math.round(v).toLocaleString('en-US')} VND`} cursor={{ fill: '#FAF9F5' }} />
              <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} />
              {['Last month', ...latest.map((r) => SCENARIOS[String(r.scenario)]), ...(trial?.kpis ? [TRIAL] : [])].map((name, i) =>
                <Bar key={name} dataKey={name} fill={BAR_COLORS[i % BAR_COLORS.length]} maxBarSize={20} radius={[3, 3, 0, 0]} isAnimationActive={false} />)}
            </BarChart>
          </ResponsiveContainer>
        </Section>

        <Section title="Weighted views by category" sub="Paid views × (1 + engagement bonus), which the rates are paid on" flush>
          <DataTable rows={views} columns={['category_code',
            { key: 'now', title: 'This month', kind: 'int' }, { key: 'prev', title: 'Last month', kind: 'int' },
            { key: 'change', title: 'Change', kind: 'change' }]} />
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
                <div>Highest floor: {format(floorAnswer.floor_ratio, 'share')}{Number(floorAnswer.floor_ratio) >= 1 ? ' (upper end of the search)' : ''} of the mean pay of the last three months (policy: {format(floorAnswer.current_floor_ratio, 'share')}).</div>
                <div className="muted">{effects(floorAnswer)}</div>
                {canChange && <Button size="small" style={{ marginTop: 8 }} onClick={() => tryValue('floor_ratio', Math.floor(Number(floorAnswer.floor_ratio) * 10000) / 100)}>Try this value</Button>}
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
                {Number(fundAnswer.budget_vnd) < Number(fundAnswer.current_budget_vnd)
                  ? <div>The current budget already keeps every cut within {format(fundAnswer.limit, 'share')}; the smallest budget that does is {format(Number(fundAnswer.budget_vnd) / 1e9, 'num')} bn VND (now {format(Number(fundAnswer.current_budget_vnd) / 1e9, 'num')} bn VND).</div>
                  : <div>Budget needed: {format(Number(fundAnswer.budget_vnd) / 1e9, 'num')} bn VND (now {format(Number(fundAnswer.current_budget_vnd) / 1e9, 'num')} bn VND).</div>}
                <div className="muted">{effects(fundAnswer)}</div>
                {canChange && <Button size="small" style={{ marginTop: 8 }} onClick={() => tryValue('fund_vnd', fundFor(Number(fundAnswer.budget_vnd)))}>Try this value</Button>}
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
        extra={<Space>
          <Input allowClear style={{ width: 200 }} placeholder="Search creator id" value={search} onChange={(e) => setSearch(e.target.value)} />
          <Select style={{ width: 240 }} value={detailRun} onChange={setDetailRun} placeholder="Choose an approach"
            options={latest.map((r) => ({ value: String(r.run_id), label: SCENARIOS[String(r.scenario)] }))} />
        </Space>} flush>
        <DataTable rows={shownCreators} onRowClick={openCreator} empty={searched ? 'No creator matches this id' : undefined}
          columns={['creator_id', 'tier_at_start', 'dominant_category_code', 'is_protected', 'payout_prev_vnd', 'payout_gross_vnd', 'change_ratio']} />
      </Section>

      <Drawer width="min(1240px, 100vw)" open={Boolean(creator)} onClose={() => setCreator(undefined)}
        title={creator ? `Creator ${creator.creator_id}` : ''}>
        {creator && (
          <>
            <KpiStrip items={[
              { label: 'Payout', value: format(first?.payout_gross_vnd ?? creator.payout_gross_vnd, 'vndShort'), note: `Last month ${format(creator.payout_prev_vnd, 'vndShort')}` },
              { label: 'Earned on views', value: format(explain.reduce((s, r) => s + Number(r.merit_vnd_exact), 0), 'vndShort') },
              {
                label: 'Floor', value: first?.is_protected ? format(first.floor_vnd, 'vndShort') : 'Not protected',
                note: first?.is_protected
                  ? `${format(detailPolicy?.floor_ratio, 'share')} × ${format(first.payout_avg3_vnd, 'vndShort')}, the mean pay of the paid months among the last three`
                  : 'Only active Tier 1 creators paid last month have a floor',
              },
              { label: 'Top-up', value: format(first?.topup_vnd_exact, 'vndShort'), tone: Number(first?.topup_vnd_exact) > 0 ? 'warn' : undefined,
                note: first?.topup_reason ? TOPUP_REASONS[String(first.topup_reason)] ?? String(first.topup_reason) : 'Paid to keep a protected creator at the floor' },
              { label: 'Fraud correction', value: format(first?.audit_adjustment_vnd, 'vndShort'), note: 'Late fraud findings from earlier months' },
            ]} />
            <Section title="Per category" flush>
              <DataTable rows={explainRows} columns={['category_code', 'gross_qviews',
                { key: 'invalid_qviews', title: 'Fraud removed' }, { key: 'held_qviews', title: 'Held' },
                { key: 'released_qviews', title: 'Released' }, { key: 'paid_views', title: 'Paid views', kind: 'int' },
                { key: 'engagement_bonus_ratio', title: 'Bonus' }, { key: 'weighted_views', title: 'Weighted views', kind: 'int' },
                { key: 'rpm_vnd', title: 'Rate (VND)' }, { key: 'merit_vnd_exact', title: 'Earned (VND)' }]} />
            </Section>
            <p className="note">Paid views = qualified views − fraud removed − held for checks + released from earlier months. Earned on views = weighted views × rate per 1,000 views / 1,000, where weighted views = paid views × (1 + engagement bonus). Payout = earned on views + top-up + fraud correction.</p>
          </>
        )}
      </Drawer>
    </>
  )
}
