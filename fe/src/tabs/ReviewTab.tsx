import { useEffect, useState } from 'react'
import { Select } from 'antd'
import { api, type Row } from '../api'
import { DataTable } from '../DataTable'
import { format, userName, monthName } from '../format'
import { KpiStrip, PageHead, Section } from '../ui'
import { SEGMENT_ORDER, type TabProps } from './types'

const INSIGHTS: Record<string, [string, string]> = {
  Q10: ['Tier 1 retention', 'Tier 1 creators who left or went inactive during the quarter'],
  Q15: ['New creators', 'Traffic, videos and income in their first 90 days'],
  X1: ['Recommendation tests', 'Click rate and viewing time by model version and test group'],
  X2: ['Traffic concentration', 'How much of the traffic goes to the largest creators'],
  X4: ['Viewing quality', 'Completion by device and app version'],
  X5: ['Payout by province', 'Approved payouts by creator location'],
  X6: ['Data freshness', 'How long after the event each source row reaches the warehouse; event logs arrive with the monthly batch'],
}

export function ReviewTab({ month, version, status }: TabProps) {
  const [review, setReview] = useState<Row[]>([])
  const [reviewError, setReviewError] = useState<string>()
  const [insight, setInsight] = useState('X2')
  const [rows, setRows] = useState<Row[]>([])
  const [insightError, setInsightError] = useState<string>()
  const [plan, setPlan] = useState<Row>()

  useEffect(() => {
    api.get(`/api/exposure/${month}/review`)
      .then((r) => { setReview(r.sort((a, b) => SEGMENT_ORDER.indexOf(String(a.segment_code)) - SEGMENT_ORDER.indexOf(String(b.segment_code)))); setReviewError(undefined) })
      .catch((e) => { setReview([]); setReviewError(e.message) })
    api.get<{ plans: Row[] }>(`/api/exposure/${month}/plans`).then((r) => setPlan(r.plans.find((p) => p.status === 'APPROVED')))
  }, [month, version])
  useEffect(() => {
    api.get(`/api/analytics/${insight}?month=${month}`)
      // An aggregate over a month without data returns one row of nulls; show it as no data.
      .then((r: Row[]) => { setRows(r.filter((row) => Object.values(row).some((v) => v != null))); setInsightError(undefined) })
      .catch((e) => setInsightError(e.message))
  }, [insight, month, version])

  const total = (key: string) => review.reduce((s, r) => s + Number(r[key] ?? 0), 0)
  const payError = total('forecast_pay_vnd') ? total('actual_pay_vnd') / total('forecast_pay_vnd') - 1 : NaN

  return (
    <>
      <PageHead title="Review" />
      {reviewError && <div className="notice calm">{reviewError}. The comparison appears once a plan was approved and the month's payout is approved.</div>}

      {review.length > 0 && (
        <>
          <KpiStrip items={[
            { label: 'Delivered impressions', value: format(total('delivered_m'), 'million'), note: `Planned ${format(total('planned_m'), 'million')}` },
            { label: 'Forecast pay', value: format(total('forecast_pay_vnd'), 'vndShort'), note: 'At last month\'s rates scaled by last month\'s traffic / capacity' },
            { label: 'Actual pay', value: format(total('actual_pay_vnd'), 'vndShort'), note: `Forecast error ${format(payError, 'change')}`,
              tone: Math.abs(payError) > 0.15 ? 'warn' : undefined },
            { label: 'Top-up paid', value: format(total('actual_topup_vnd'), 'vndShort'), note: `Forecast ${format(total('forecast_topup_vnd'), 'vndShort')}` },
          ]} />
          <Section title="Plan against actual" flush sub={plan
            ? `Per creator group, against plan ${String(plan.plan_id)} (policy v${String(plan.policy_version)}), approved by ${userName(plan.decided_by)}`
            : 'Per creator group'}>
            <DataTable rows={review} columns={[
              'segment_code',
              { key: 'planned_m', title: 'Planned impressions', kind: 'million' },
              { key: 'delivered_m', title: 'Delivered impressions', kind: 'million' },
              { key: 'delivery_gap', title: 'Delivery gap', kind: 'change' },
              { key: 'forecast_pay_vnd', title: 'Forecast pay (VND)', kind: 'vnd' },
              { key: 'actual_pay_vnd', title: 'Actual pay (VND)', kind: 'vnd' },
              { key: 'forecast_error', title: 'Forecast error', kind: 'change' },
              { key: 'forecast_topup_vnd', title: 'Forecast top-up (VND)', kind: 'vnd' },
              { key: 'actual_topup_vnd', title: 'Top-up paid (VND)', kind: 'vnd' },
            ]} />
          </Section>
        </>
      )}

      <Section title="Insights" sub={INSIGHTS[insight][1]}
        extra={<Select style={{ width: 220 }} value={insight} onChange={setInsight}
          options={Object.entries(INSIGHTS).map(([key, [title]]) => ({ value: key, label: title }))} />} flush>
        {insightError ? <div className="notice" style={{ margin: 16 }}>{insightError}</div>
          : <DataTable rows={rows} columns={rows[0] ? Object.keys(rows[0]) : []}
              empty={status.loaded ? 'No data for this month' : `${monthName(month)} has not been loaded yet, so there is no traffic or pay to analyse.`} />}
      </Section>
    </>
  )
}
