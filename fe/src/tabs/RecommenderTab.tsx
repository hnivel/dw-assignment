import { useEffect, useState } from 'react'
import { App, Button } from 'antd'
import { api, type Row } from '../api'
import { DataTable } from '../DataTable'
import { format, monthName } from '../format'
import { KpiStrip, PageHead, Section, useAction } from '../ui'
import { SEGMENT_ORDER, type TabProps } from './types'

type Summary = {
  creators: Record<string, number>; organic_impressions: Record<string, number>; impressions: Record<string, number>
  organic_views: Record<string, number>; views: Record<string, number>; multipliers: Record<string, number>; qualified_views: number
}

const sum = (values: Record<string, number>) => Object.values(values).reduce((a, b) => a + b, 0)

export function RecommenderTab({ month, version, refresh, user, status }: TabProps) {
  const { message } = App.useApp()
  const { busy, run } = useAction(refresh, message)
  const [plans, setPlans] = useState<{ plans: Row[]; segments: Row[] }>({ plans: [], segments: [] })
  const [summary, setSummary] = useState<Summary>()

  useEffect(() => { api.get<{ plans: Row[]; segments: Row[] }>(`/api/exposure/${month}/plans`).then(setPlans) }, [month, version])

  const approved = plans.plans.find((p) => p.status === 'APPROVED')
  const planned = plans.segments.filter((s) => s.plan_id === approved?.plan_id)
    .sort((a, b) => SEGMENT_ORDER.indexOf(String(a.segment_code)) - SEGMENT_ORDER.indexOf(String(b.segment_code)))

  const runMonth = () => run(`${monthName(month)} has run`, async () => setSummary(await api.post<Summary>(`/api/world/${month}/simulate`)))

  const delivered = summary && SEGMENT_ORDER.map((s) => ({
    segment_code: s, creators: summary.creators[s], organic: summary.organic_impressions[s], impressions: summary.impressions[s],
    multiplier: summary.multipliers[s], organic_views: summary.organic_views[s], views: summary.views[s],
  }))

  return (
    <>
      <PageHead
        title="Recommender"
        actions={user === 'analyst' && (
          <Button type="primary" size="large" loading={busy} disabled={status.simulated} onClick={runMonth}>Run the month</Button>
        )}
      />
      {!approved && <div className="notice">No plan is approved for {monthName(month)}. The month runs on organic traffic: the recommender serves each group what it would earn on its own.</div>}
      {status.simulated && !summary && <div className="notice calm">{monthName(month)} has already run. Delivered traffic per group appears in Review once the month's data is loaded.</div>}

      {approved && (
        <Section title="Approved plan" sub={`Approved by ${String(approved.decided_by)} on ${format(approved.decided_at, 'datetime')}`} flush>
          <DataTable rows={planned} columns={[
            'segment_code',
            { key: 'last_impressions_m', title: 'Last month', kind: 'million' },
            { key: 'planned_impressions_m', title: 'Planned', kind: 'million' },
            { key: 'change_ratio', title: 'Change', kind: 'change' },
          ]} />
        </Section>
      )}

      {summary && delivered && (
        <>
          <KpiStrip items={[
            { label: 'Impressions served', value: format(sum(summary.impressions) / 1e6, 'million'), note: `Organic would have been ${format(sum(summary.organic_impressions) / 1e6, 'million')}` },
            { label: 'Views', value: format(sum(summary.views) / 1e6, 'million'), note: `Organic ${format(sum(summary.organic_views) / 1e6, 'million')}` },
            { label: 'Qualified views', value: format(summary.qualified_views / 1e6, 'million'), note: 'Watched long enough to count for pay' },
            { label: 'Active creators', value: format(sum(summary.creators), 'int'), note: `${format(summary.creators.NEW, 'int')} new` },
          ]} />
          <Section title="What the month delivered" sub="Planned traffic against what the groups would have earned organically" flush>
            <DataTable rows={delivered} columns={[
              'segment_code', 'creators',
              { key: 'organic', title: 'Organic impressions', kind: 'int' },
              { key: 'impressions', title: 'Impressions served', kind: 'int' },
              { key: 'multiplier', title: 'vs organic', kind: 'times' },
              { key: 'organic_views', title: 'Organic views', kind: 'int' },
              { key: 'views', title: 'Views', kind: 'int' },
            ]} />
          </Section>
        </>
      )}
    </>
  )
}
