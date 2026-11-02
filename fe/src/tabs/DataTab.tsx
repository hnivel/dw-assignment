import { useEffect, useState } from 'react'
import { App, Button } from 'antd'
import { api, type Row } from '../api'
import { DataTable } from '../DataTable'
import { format, monthName, type Kind } from '../format'
import { KpiStrip, PageHead, Section, useAction } from '../ui'
import type { MonthOverview, TabProps } from './types'

const TABLE_NAMES: Record<string, string> = {
  fact_video_daily: 'Video statistics', mart_creator_category_month: 'Monthly views', map_creator_identity: 'Creator IDs',
  stg_rejected: 'Incoming events', dss_run_creator_payout: 'Payout runs',
}

// check id: [business name, how the measured value and the limit are shown]
const CHECKS: Record<string, [string, Kind]> = {
  DQ_UNMAPPED: ['Views on videos without a known category', 'share'],
  DQ_PENDING: ['Views still waiting for fraud checks', 'share'],
  DQ_VIEW_IDENTITY: ['Creators whose view totals do not add up', 'int'],
  DQ_UNMATCHED_ID: ['Creator IDs not matched across systems', 'int'],
  DQ_NO_CREATOR: ['Impressions waiting for their video to arrive', 'int'],
  DQ_RUN_DUPLICATE: ['Duplicate lines in payout calculations', 'int'],
}

const checkPill = (status: unknown) => {
  const s = String(status)
  return <span className={`pill ${s === 'PASS' ? 'passed' : s === 'WARN' ? 'warn' : 'failed'}`}>{s === 'PASS' ? 'Pass' : s === 'WARN' ? 'Warning' : 'Fail'}</span>
}

export function DataTab({ month, version, refresh }: TabProps) {
  const { message } = App.useApp()
  const { busy, run } = useAction(refresh, message)
  const [overview, setOverview] = useState<MonthOverview>()
  const [selectedId, setSelectedId] = useState<string>()

  useEffect(() => { api.get<MonthOverview>(`/api/months/${month}`).then(setOverview) }, [month, version])

  const snapshots = overview?.snapshots ?? []
  const latest = snapshots[snapshots.length - 1]
  const selected = snapshots.find((s) => s.snapshot_id === selectedId) ?? latest
  const checks = (selected?.dq_report as Row[] | undefined) ?? []
  const warnings = checks.filter((c) => c.status === 'WARN').length
  const failures = checks.filter((c) => c.status === 'FAIL').length

  return (
    <>
      <PageHead
        title="Month data"
        lead={`Freeze ${monthName(month)} as known on the cut-off date and check it before any payout is calculated.`}
        actions={<Button type="primary" size="large" loading={busy}
          onClick={() => run('Month data prepared', () => api.post('/api/snapshots', { month_key: month }))}>Prepare month data</Button>}
      />

      <KpiStrip items={[
        { label: 'Latest snapshot', value: latest ? String(latest.snapshot_id).replace('SNAP-', '') : 'None', note: latest ? `by ${latest.created_by}` : 'Prepare the month to start' },
        { label: 'Data checks', value: latest ? (latest.dq_passed ? 'Passed' : 'Failed') : '-', tone: latest ? (latest.dq_passed ? 'good' : 'bad') : undefined, note: latest ? 'Payouts can be approved' : undefined },
        { label: 'Warnings', value: String(warnings), tone: warnings ? 'warn' : undefined, note: `${failures} failing` },
        { label: 'Fraud checks counted up to', value: latest ? format(latest.audit_as_of, 'datetime').split(',')[0] : '-', note: 'Later checks are settled next month' },
      ]} />

      <Section title="Snapshots" sub="Each payout calculation uses one snapshot. Click a row to see its checks.">
        <DataTable rows={snapshots} onRowClick={(r) => setSelectedId(String(r.snapshot_id))}
          columns={['snapshot_id', 'audit_as_of', { key: 'dq_passed', title: 'Data checks', render: (r) => checkPill(r.dq_passed ? 'PASS' : 'FAIL') }, 'created_by', 'created_at']}
          empty="No snapshot for this month yet" />
      </Section>

      {selected && (
        <Section title="Data checks" sub={`Snapshot ${String(selected.snapshot_id)}`}>
          <DataTable rows={checks}
            columns={[
              { key: 'check_name', render: (r) => CHECKS[String(r.check_id)]?.[0] ?? String(r.check_name) },
              { key: 'target_table', render: (r) => TABLE_NAMES[String(r.target_table)] ?? String(r.target_table) },
              { key: 'metric_value', kind: 'num', render: (r) => <span className="num">{format(r.metric_value, CHECKS[String(r.check_id)]?.[1] ?? 'num')}</span> },
              { key: 'threshold', kind: 'num', render: (r) => <span className="num">{format(r.threshold, CHECKS[String(r.check_id)]?.[1] ?? 'num')}</span> },
              { key: 'status', title: 'Result', render: (r) => checkPill(r.status) }]} />
        </Section>
      )}

      <Section title="Decisions" sub="Every submission, approval and rejection this month">
        <DataTable rows={overview?.log ?? []} columns={['changed_at', 'object_id', 'from_status', 'to_status', 'user_id', 'comment']}
          empty="No decisions yet" />
      </Section>
    </>
  )
}
