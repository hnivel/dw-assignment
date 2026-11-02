import { useEffect, useMemo, useState } from 'react'
import { App, Button, Col, Form, InputNumber, Row as GridRow, Space } from 'antd'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, type Row } from '../api'
import { DataTable } from '../DataTable'
import { format, monthName } from '../format'
import { KpiStrip, PageHead, ResultPill, Section, StatusPill, useAction } from '../ui'
import type { TabProps } from './types'

type Plans = { plans: Row[]; segments: Row[] }
type Settings = { s_new: number; tenure_days: number; psi: number; lambda_max: number }

const DEFAULTS: Settings = { s_new: 15, tenure_days: 90, psi: 80, lambda_max: 120 }
const SEGMENT_ORDER = ['NEW', 'T3', 'T2', 'T1']
const bySegment = (a: Row, b: Row) => SEGMENT_ORDER.indexOf(String(a.segment_code)) - SEGMENT_ORDER.indexOf(String(b.segment_code))

export function ExposureTab({ month, version, refresh }: TabProps) {
  const { message } = App.useApp()
  const { busy, run } = useAction(refresh, message)
  const [form] = Form.useForm<Settings>()
  const [settings, setSettings] = useState<Settings>(DEFAULTS)
  const [baseline, setBaseline] = useState<Row[]>([])
  const [baselineError, setBaselineError] = useState<string>()
  const [plans, setPlans] = useState<Plans>({ plans: [], segments: [] })
  const [review, setReview] = useState<Row[]>()
  const [selectedPlan, setSelectedPlan] = useState<string>()

  useEffect(() => {
    api.get(`/api/exposure/${month}/baseline?tenure_days=${settings.tenure_days}&psi=${settings.psi / 100}`)
      .then((rows) => { setBaseline(rows.sort(bySegment)); setBaselineError(undefined) })
      .catch((error) => { setBaseline([]); setBaselineError(error.message) })
  }, [month, version, settings.tenure_days, settings.psi])

  useEffect(() => {
    api.get<Plans>(`/api/exposure/${month}/plans`).then(setPlans)
    api.get(`/api/exposure/${month}/review`).then((r) => setReview(r.sort(bySegment))).catch(() => setReview(undefined))
  }, [month, version])

  const solved = plans.plans.filter((p) => p.solver_status === 'OPTIMAL')
  const shown = plans.plans.find((p) => p.plan_id === selectedPlan) ?? solved[solved.length - 1]
  const shownSegments = plans.segments.filter((s) => s.plan_id === shown?.plan_id).sort(bySegment)
  const maxShare = Number(baseline[0]?.s_new_max)
  const baselineWatch = baseline.reduce((sum, r) => sum + Number(r.w) * Number(r.x0_k), 0)
  const baselineNewShare = useMemo(() => {
    const total = baseline.reduce((sum, r) => sum + Number(r.x0_k), 0)
    return total ? Number(baseline.find((r) => r.segment_code === 'NEW')?.x0_k ?? 0) / total : 0
  }, [baseline])

  const curve = solved
    .map((p) => ({ share: Number(p.s_new) * 100, hours: Number(p.objective_watch_hours) }))
    .sort((a, b) => a.share - b.share)

  const calculate = () => form.validateFields().then((v) => run('Plan calculated', () => api.post('/api/exposure/plans', {
    month_key: month, s_new: v.s_new / 100, tenure_days: v.tenure_days, psi: v.psi / 100, lambda_max: v.lambda_max / 100,
  })))

  const topup = shownSegments.reduce((sum, s) => sum + Number(s.forecast_topup_vnd), 0)
  const plannedNew = Number(shownSegments.find((s) => s.segment_code === 'NEW')?.planned_impressions_k ?? 0)
  const plannedTotal = shownSegments.reduce((sum, s) => sum + Number(s.planned_impressions_k), 0)

  return (
    <>
      <PageHead
        title="Traffic plan"
        lead={`Decide how much feed traffic goes to new creators in ${monthName(month)}, and see what it costs in watch time and top-ups.`}
        actions={<Button type="primary" size="large" loading={busy} disabled={Boolean(baselineError)} onClick={calculate}>Calculate plan</Button>}
      />

      {shown && (
        <KpiStrip items={[
          { label: 'Traffic to new creators', value: format(plannedTotal ? plannedNew / plannedTotal : 0, 'share'), note: `Last month ${format(baselineNewShare, 'share')}` },
          { label: 'Watch time vs last month', value: format(baselineWatch ? Number(shown.objective_watch_hours) / baselineWatch - 1 : 0, 'change'),
            tone: Number(shown.objective_watch_hours) < baselineWatch ? 'warn' : 'good', note: `${format(shown.objective_watch_hours, 'int')} hours` },
          { label: 'Forecast top-up for protected creators', value: format(topup, 'vndShort'), tone: topup > 0 ? 'warn' : 'good', note: 'At last month\'s rates' },
          { label: 'Plan status', value: String(shown.status).charAt(0) + String(shown.status).slice(1).toLowerCase(),
            tone: shown.status === 'APPROVED' ? 'good' : undefined, note: String(shown.plan_id) },
        ]} />
      )}

      <div className="grid-2" style={{ marginBottom: 20 }}>
        <Section title="Plan settings">
          <Form form={form} layout="vertical" requiredMark={false} initialValues={DEFAULTS}
            onValuesChange={(_, all) => setSettings(all)}>
            <GridRow gutter={16}>
              <Col span={12}>
                <Form.Item name="s_new" label="Minimum traffic share for new creators" rules={[{ required: true }]}>
                  <InputNumber style={{ width: '100%' }} min={0} max={100} step={1} addonAfter="%" className="num" />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="tenure_days" label="A creator is new for the first" rules={[{ required: true }]}>
                  <InputNumber style={{ width: '100%' }} min={1} step={15} addonAfter="days" className="num" />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="psi" label="Established creators keep at least" rules={[{ required: true }]}>
                  <InputNumber style={{ width: '100%' }} min={0} max={100} step={5} addonAfter="% of last month" className="num" />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="lambda_max" label="and get at most" rules={[{ required: true }]}>
                  <InputNumber style={{ width: '100%' }} min={100} step={5} addonAfter="% of last month" className="num" />
                </Form.Item>
              </Col>
            </GridRow>
          </Form>
          {Number.isFinite(maxShare) && (
            <p className="note">With these limits, new creators can get at most <b className="num">{format(maxShare, 'share')}</b> of traffic.</p>
          )}
          {baselineError && <div className="notice">{baselineError}</div>}
        </Section>

        <Section title="Last month by segment" sub="Starting point of the plan" flush>
          <DataTable rows={baseline} columns={['segment_code', 'x0_k', 'w', 'p']} />
        </Section>
      </div>

      <div className="grid-even">
        <Section title="Plans this month" sub="Click a plan to see its detail" flush>
          <DataTable rows={plans.plans} onRowClick={(p) => setSelectedPlan(String(p.plan_id))} columns={[
            'plan_id', 's_new',
            { key: 'band', title: 'Established creators keep', render: (p) => <span className="num">{format(p.psi, 'share')} to {format(p.lambda_max, 'share')}</span> },
            { key: 'solver_status', title: 'Result', render: (p) => <ResultPill result={p.solver_status} /> },
            { key: 'status', title: 'Status', render: (p) => <StatusPill status={p.status} /> },
            {
              key: 'actions', title: '', render: (p) => (
                <Space size={4} onClick={(e) => e.stopPropagation()}>
                  {p.status === 'DRAFT' && p.solver_status === 'OPTIMAL' &&
                    <Button size="small" onClick={() => run('Sent for approval', () => api.post(`/api/plans/${p.plan_id}/submit`))}>Send for approval</Button>}
                  {p.status === 'SUBMITTED' && <Button size="small" type="primary" onClick={() => run('Approved', () => api.post(`/api/plans/${p.plan_id}/approve`))}>Approve</Button>}
                  {p.status === 'SUBMITTED' && <Button size="small" danger onClick={() => run('Rejected', () => api.post(`/api/plans/${p.plan_id}/reject`))}>Reject</Button>}
                </Space>
              ),
            },
          ]} empty="No plan yet" />
        </Section>

        <Section title="Watch time as the new-creator share grows" sub="One point per calculated plan">
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={curve} margin={{ top: 8, right: 16, left: 8, bottom: 8 }}>
              <CartesianGrid vertical={false} stroke="#e1ddd2" />
              <XAxis dataKey="share" type="number" domain={['dataMin', 'dataMax']} tickLine={false} unit="%"
                tick={{ fontSize: 12, fontFamily: 'IBM Plex Mono' }} axisLine={{ stroke: '#c9c3b5' }} />
              <YAxis domain={['auto', 'auto']} tickLine={false} axisLine={false} width={80}
                tick={{ fontSize: 12, fontFamily: 'IBM Plex Mono' }} tickFormatter={(v: number) => Math.round(v).toLocaleString('en-US')} />
              <Tooltip formatter={(v: number) => [`${Math.round(v).toLocaleString('en-US')} hours`, 'Watch time']}
                labelFormatter={(v) => `New creators ${v}%`} />
              <Line dataKey="hours" stroke="#1f5c4a" strokeWidth={2} dot={{ r: 3, fill: '#1f5c4a' }} />
            </LineChart>
          </ResponsiveContainer>
        </Section>
      </div>

      <Section title="Plan detail by segment" sub={shown ? `Plan ${shown.plan_id}` : undefined} flush>
        <DataTable rows={shownSegments} columns={['segment_code', 'planned_impressions_k', 'multiplier', 'income_change_ratio',
          'forecast_watch_hours', 'forecast_merit_vnd', 'forecast_topup_vnd']} empty="Calculate a plan to see its detail" />
      </Section>

      <Section title="Approved plan against what happened" sub="Traffic delivered and payout, per segment" flush>
        <DataTable rows={review ?? []} columns={['segment_code', 'planned_k', 'delivered_k', 'delivery_gap', 'forecast_merit_vnd', 'actual_merit_vnd', 'forecast_error']}
          empty="Available once the month has an approved plan and an approved payout" />
      </Section>
    </>
  )
}
