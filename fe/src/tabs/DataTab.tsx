import { useEffect, useState } from 'react'
import { App, Button, Col, Form, InputNumber, Row as GridRow } from 'antd'
import { api, type Row } from '../api'
import { DataTable } from '../DataTable'
import { format, monthName, type Kind } from '../format'
import { CheckPill, KpiStrip, PageHead, Section, useAction } from '../ui'
import type { MonthOverview, TabProps } from './types'

type Layers = { batches: Row[]; rejects: Row[] }

const SOURCES: Record<string, string> = {
  AuditResults: 'Fraud audit results', capacity_forecast: 'Traffic forecast', category_mapping: 'Category mapping',
  contract: 'Creator contracts', country_mapping: 'Country mapping', creator: 'Creators', creator_payout: 'Past payouts',
  fund_budget: 'Fund budget', holiday_calendar: 'Holiday calendar', impression: 'Impressions (events)',
  impression_daily: 'Impressions (daily)', play_events: 'Plays', province_mapping: 'Province mapping',
  video_catalog: 'Videos', video_daily_stats: 'Video statistics (daily)',
}

const RULES: Record<string, string> = {
  NO_CREATOR: 'Creator not known yet', BAD_DATE: 'Invalid date', BAD_CODE: 'Unknown code', BAD_AMOUNT: 'Invalid amount',
}

// check id: [plain name, how the measured value and the limit are shown]
const CHECKS: Record<string, [string, Kind]> = {
  DQ_BUDGET: ['The fund for the month is set and reasonable', 'num'],
  DQ_LAYERS: ['View counts agree between loading layers', 'int'],
  DQ_NO_CREATOR: ['Events whose creator is not known yet', 'int'],
  DQ_PENDING: ['Views still waiting for fraud checks', 'share'],
  DQ_RUN_DUPLICATE: ['Duplicate lines in payout calculations', 'int'],
  DQ_UNMAPPED: ['Views on videos without a known category', 'share'],
}

const BUSINESS_CHECKS = new Set(['DQ_UNMAPPED', 'DQ_BUDGET', 'DQ_PENDING'])

// field: [label, check it limits]
const LIMITS: [string, string, string][] = [
  ['unmapped_max_share', 'Views on videos without a known category, at most', 'Check 3'],
  ['reserve_max_ratio', 'Reserve held back by Finance, at most', 'Check 4'],
  ['fund_change_max_ratio', 'Change of the fund against last month, at most', 'Check 4'],
  ['pending_max_share', 'Views still waiting for fraud checks, at most', 'Check 5'],
]

function layerTable(batches: Row[]) {
  const latest = new Map<string, Row>()
  for (const b of batches) latest.set(`${b.table_name}/${b.layer}`, b)
  const tables = [...new Set(batches.map((b) => String(b.table_name)))]
  return tables.map((t) => ({
    source: SOURCES[t] ?? t,
    raw: latest.get(`${t}/raw`)?.row_count, rejected: latest.get(`${t}/rejected`)?.row_count, core: latest.get(`${t}/core`)?.row_count,
  }))
}

export function DataTab({ month, version, refresh, user, status }: TabProps) {
  const { message } = App.useApp()
  const { busy, run } = useAction(refresh, message)
  const [overview, setOverview] = useState<MonthOverview>()
  const [layers, setLayers] = useState<Layers>({ batches: [], rejects: [] })
  const [ruleSets, setRuleSets] = useState<Row[]>([])
  const [limitsForm] = Form.useForm()

  useEffect(() => {
    api.get<MonthOverview>(`/api/months/${month}/overview`).then(setOverview)
    api.get<Layers>(`/api/etl/${month}/layers`).then(setLayers)
    api.get<Row[]>('/api/dq-rules').then(setRuleSets)
  }, [month, version])

  const rules = ruleSets[0]
  useEffect(() => {
    if (rules) limitsForm.setFieldsValue(Object.fromEntries(LIMITS.map(([key]) => [key, Number(rules[key]) * 100])))
  }, [rules, limitsForm])
  const canSetLimits = user === 'approver' || user === 'finance'
  const saveLimits = () => limitsForm.validateFields().then((values) => run('Quality limits saved as a new version', () =>
    api.post('/api/dq-rules', Object.fromEntries(LIMITS.map(([key]) => [key, values[key] / 100])))))

  const snapshot = overview?.snapshots[overview.snapshots.length - 1]
  const checks = (snapshot?.dq_report as Row[] | undefined) ?? []
  const count = (result: string) => checks.filter((c) => c.status === result).length
  const isAnalyst = user === 'analyst'

  return (
    <>
      <PageHead
        title="Month data"
        actions={isAnalyst && (
          <>
            <Button size="large" loading={busy} disabled={!status.simulated}
              onClick={() => run('Sources loaded', () => api.post(`/api/etl/${month}`))}>Load from sources</Button>
            <Button type="primary" size="large" loading={busy} disabled={!status.loaded}
              onClick={() => run('Month frozen and checked', () => api.post('/api/snapshots', { month_key: month }))}>Freeze month and run checks</Button>
          </>
        )}
      />
      {!status.simulated && <div className="notice">{monthName(month)} has not run yet, so there is nothing to load. Run the month in step 02 first.</div>}

      <KpiStrip items={[
        { label: 'Loaded as of', value: layers.batches[0] ? format(layers.batches[layers.batches.length - 1].as_of, 'datetime').split(',')[0] : 'Not loaded', note: 'Cut-off for this month' },
        { label: 'Quality gate', value: snapshot ? (snapshot.dq_passed ? 'Passed' : 'Failed') : 'Not run', tone: snapshot ? (snapshot.dq_passed ? 'good' : 'bad') : undefined,
          note: snapshot ? `Frozen ${format(snapshot.created_at, 'datetime')}` : 'Freeze the month to run it' },
        { label: 'Warnings', value: String(count('WARN')), tone: count('WARN') ? 'warn' : undefined, note: `${count('FAIL')} failing` },
        { label: 'Rows set aside', value: format(layers.rejects.reduce((s, r) => s + Number(r.rows), 0), 'int'), note: 'Not yet resolved, all months' },
      ]} />

      {snapshot && (
        <Section title="Quality gate" sub="Six checks run when the month is frozen. Only a payout calculated on a month that passed the gate can be approved.">
          <DataTable rows={checks} columns={[
            { key: 'check', title: 'Check', render: (r) => CHECKS[String(r.check_id)]?.[0] ?? String(r.check_name) },
            { key: 'metric_value', title: 'Measured', kind: 'num', render: (r) => <span className="num">{format(r.metric_value, CHECKS[String(r.check_id)]?.[1] ?? 'num')}</span> },
            { key: 'threshold', title: 'Limit', kind: 'num', render: (r) => <span className="num">{format(r.threshold, CHECKS[String(r.check_id)]?.[1] ?? 'num')}</span> },
            { key: 'set_by', title: 'Limit set by', render: (r) => BUSINESS_CHECKS.has(String(r.check_id))
              ? `Business (version ${snapshot.dq_rule_version ?? 1})` : 'Fixed (technical)' },
            { key: 'status', title: 'Result', render: (r) => <CheckPill status={r.status} /> },
          ]} />
        </Section>
      )}

      <Section title="Business limits of the quality gate"
        sub={rules ? `Version ${rules.version}, saved by ${rules.created_by}. Checks 1, 2 and 6 are technical and fixed. A new version applies the next time a month is frozen.` : 'No limits saved'}
        extra={canSetLimits && <Button onClick={saveLimits} loading={busy}>Save as new version</Button>}>
        <Form form={limitsForm} layout="vertical" requiredMark={false} disabled={!canSetLimits}>
          <GridRow gutter={16}>
            {LIMITS.map(([key, label, check]) => (
              <Col span={12} key={key}>
                <Form.Item name={key} label={`${label} (${check})`} rules={[{ required: true, message: 'Required' }]} style={{ marginBottom: 14 }}>
                  <InputNumber style={{ width: '100%' }} min={0} max={key === 'fund_change_max_ratio' ? 1000 : 100} step={1} addonAfter="%" className="num" />
                </Form.Item>
              </Col>
            ))}
          </GridRow>
        </Form>
        {!canSetLimits && <div className="sub">Only the approver or Finance can change these limits.</div>}
      </Section>

      <div className="grid-2">
        <Section title="Rows set aside" sub="Rows that failed a loading rule and wait for a fix in the source" flush>
          <DataTable rows={layers.rejects} empty="Nothing set aside" columns={[
            { key: 'source_table', title: 'Source', render: (r) => SOURCES[String(r.source_table)] ?? String(r.source_table) },
            { key: 'rule_id', title: 'Reason', render: (r) => RULES[String(r.rule_id)] ?? String(r.rule_id) },
            { key: 'rows', title: 'Rows', kind: 'int' },
          ]} />
        </Section>
        <Section title="Loaded rows per source" sub="As received, set aside, and accepted into the warehouse" flush>
          <DataTable rows={layerTable(layers.batches)} pageSize={20} empty="Not loaded yet" columns={[
            { key: 'source', title: 'Source' },
            { key: 'raw', title: 'Received', kind: 'int' },
            { key: 'rejected', title: 'Set aside', kind: 'int' },
            { key: 'core', title: 'Accepted', kind: 'int' },
          ]} />
        </Section>
      </div>
    </>
  )
}
