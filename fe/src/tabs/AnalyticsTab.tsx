import { useEffect, useState } from 'react'
import { api, type Row } from '../api'
import { DataTable } from '../DataTable'
import { monthName } from '../format'
import { PageHead, Section } from '../ui'
import type { TabProps } from './types'

const TITLES: Record<string, [string, string]> = {
  Q10: ['Tier 1 retention', 'Tier 1 creators who left or went inactive during the quarter'],
  Q15: ['New creators', 'Traffic, videos and income in their first 90 days'],
  X1: ['Recommendation tests', 'Click rate and viewing time by model version and test group'],
  X2: ['Traffic concentration', 'How much of the traffic goes to the largest creators'],
  X4: ['Viewing quality', 'Completion by device and app version'],
  X5: ['Payout by province', 'Approved payouts by creator location'],
  X6: ['Data freshness', 'How late data arrives from each source'],
}

export function AnalyticsTab({ month, version }: TabProps) {
  const [list, setList] = useState<Row[]>([])
  const [name, setName] = useState('X2')
  const [rows, setRows] = useState<Row[]>([])
  const [error, setError] = useState<string>()

  useEffect(() => { api.get('/api/analytics').then(setList) }, [])
  useEffect(() => {
    api.get(`/api/analytics/${name}?month_key=${month}`)
      .then((r) => { setRows(r); setError(undefined) })
      .catch((e) => setError(e.message))
  }, [name, month, version])

  return (
    <>
      <PageHead title="Insights" lead={`Further views of ${monthName(month)} from the same data, beyond the payout and traffic decisions.`} />
      <div style={{ display: 'grid', gridTemplateColumns: '260px 1fr', gap: 20, alignItems: 'start' }}>
        <ol className="steps" style={{ background: 'var(--surface)', border: '1px solid var(--rule)', borderRadius: 3, padding: 6 }}>
          {list.map((a) => {
            const key = String(a.name)
            return (
              <li key={key}>
                <button className={key === name ? 'active' : undefined} onClick={() => setName(key)} style={{ gridTemplateColumns: '1fr' }}>
                  <span>{TITLES[key]?.[0] ?? String(a.title)}</span>
                </button>
              </li>
            )
          })}
        </ol>
        <Section title={TITLES[name]?.[0] ?? name} sub={TITLES[name]?.[1]} flush>
          {error ? <div className="notice" style={{ margin: 16 }}>{error}</div>
            : <DataTable rows={rows} columns={rows[0] ? Object.keys(rows[0]) : []} empty="No data for this month" />}
        </Section>
      </div>
    </>
  )
}
