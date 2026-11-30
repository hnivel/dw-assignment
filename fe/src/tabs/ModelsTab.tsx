import { useEffect, useState } from 'react'
import { App, Button } from 'antd'
import { api, type Row } from '../api'
import { DataTable } from '../DataTable'
import { format, formatCategoryRules, monthName, PAYOUT_RULES, PLAN_POLICY } from '../format'
import { PageHead, ResultPill, Section, StatusPill, useAction } from '../ui'
import type { MonthOverview, TabProps } from './types'

const MODEL_TITLES: Record<string, string> = {
  'Pay LP': 'Recommended payout split', 'B1 keep rates': "Keep last month's rates",
  'B2 uniform scaling': 'Same cut for all', 'Plan LP': 'Traffic plan',
}

function ModelCard({ model }: { model: Row }) {
  const list = (key: string, title: string) => {
    const items = (model[key] as string[] | undefined) ?? []
    return items.length > 0 && (
      <>
        <div className="label">{title}</div>
        <ul>{items.map((item) => <li key={item}><code>{item}</code></li>)}</ul>
      </>
    )
  }
  return (
    <Section title={MODEL_TITLES[String(model.name)] ?? String(model.name)} sub={`Used in ${model.used_in}`}>
      <div className="model">
        <p className="note" style={{ marginTop: 0, color: 'var(--ink-soft)' }}>{String(model.objective)}</p>
        {list('inputs', 'Takes in')}
        {list('parameters', 'Policy settings it reads')}
        {list('decisions', 'Decides')}
        {list('constraints', 'Rules it must respect')}
        {list('outputs', 'Gives back')}
        {list('model_management', 'Questions it can answer')}
      </div>
    </Section>
  )
}

export function ModelsTab({ month, version, refresh }: TabProps) {
  const { message } = App.useApp()
  const { busy, run } = useAction(refresh, message)
  const [models, setModels] = useState<Row[]>([])
  const [overview, setOverview] = useState<MonthOverview>()
  const [runs, setRuns] = useState<Row[]>([])

  useEffect(() => { api.get('/api/models').then(setModels) }, [])
  useEffect(() => {
    api.get<MonthOverview>(`/api/months/${month}/overview`).then(setOverview)
    api.get(`/api/runs?month=${month}`).then(setRuns)
  }, [month, version])

  const reproduce = (runId: unknown) => run('Reproduction checked', async () => {
    const result = await api.post(`/api/runs/${runId}/rerun`)
    if (result.matches) message.success(`Reproduced exactly: ${format(result.creators, 'int')} creators, same payouts`)
    else message.warning(`Differs from the stored run by up to ${format(result.max_diff_vnd, 'vnd')} VND`)
  })

  return (
    <>
      <PageHead title="Models" />

      <div className="grid-even">{models.map((m) => <ModelCard key={String(m.name)} model={m} />)}</div>

      <Section title="Policy versions" sub={monthName(month)} flush>
        <DataTable rows={overview?.policies ?? []} empty="No policy" columns={[
          { key: 'version', title: 'Version', kind: 'int' },
          ...[...PLAN_POLICY, ...PAYOUT_RULES.slice(0, 1)].map((f) => ({ key: f.key, title: f.title, kind: f.percent ? 'share' as const : 'num' as const })),
          { key: 'category_rules', title: 'Category priorities', render: (r) => formatCategoryRules(r.category_rules) },
          'created_by', 'created_at',
        ]} />
      </Section>

      <Section title="Run registry" sub="Every payout calculation of the month. Reproducing recalculates from the frozen data and compares." flush>
        <DataTable rows={runs} empty="No runs" columns={[
          'scenario',
          { key: 'policy_version', title: 'Policy', render: (r) => `v${r.policy_version}` },
          { key: 'solver_status', title: 'Result', render: (r) => <ResultPill result={r.solver_status} /> },
          { key: 'status', title: 'Status', render: (r) => <StatusPill status={r.status} /> },
          'created_by', 'created_at', 'decided_by',
          { key: 'paid_by', title: 'Paid by' },
          { key: 'paid_at', title: 'Paid', kind: 'datetime' },
          { key: 'actions', title: '', render: (r) => <Button size="small" loading={busy} onClick={() => reproduce(r.run_id)}>Reproduce</Button> },
        ]} />
      </Section>

      <Section title="Decision log" sub="Every submission, approval, rejection and payment of the month" flush>
        <DataTable rows={overview?.log ?? []} empty="No decisions yet" columns={['changed_at', 'object_id', 'from_status', 'to_status', 'user_id', 'comment']} />
      </Section>
    </>
  )
}
