import { useState, type ReactNode } from 'react'
import { RESULT, STATUS } from './format'

export function Section({ title, sub, extra, flush, children }: {
  title: string; sub?: ReactNode; extra?: ReactNode; flush?: boolean; children: ReactNode
}) {
  return (
    <section className="section">
      <div className="section-head">
        <div><h2>{title}</h2>{sub && <div className="sub">{sub}</div>}</div>
        {extra}
      </div>
      <div className={flush ? 'section-body flush' : 'section-body'}>{children}</div>
    </section>
  )
}

export type Kpi = { label: string; value: string; note?: string; tone?: 'good' | 'bad' | 'warn' }

export function KpiStrip({ items }: { items: Kpi[] }) {
  return (
    <div className="kpis">
      {items.map((k) => (
        <div key={k.label} className={`kpi ${k.tone ?? ''}`}>
          <div className="k-label">{k.label}</div>
          <div className="k-value">{k.value}</div>
          {k.note && <div className="k-note">{k.note}</div>}
        </div>
      ))}
    </div>
  )
}

export const StatusPill = ({ status }: { status: unknown }) =>
  <span className={`pill ${String(status).toLowerCase()}`}>{STATUS[String(status)] ?? String(status)}</span>

export const ResultPill = ({ result }: { result: unknown }) =>
  <span className={`pill ${result === 'INFEASIBLE' ? 'failed' : ''}`}>{RESULT[String(result)] ?? String(result)}</span>

export function PageHead({ title, lead, actions }: { title: string; lead: string; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div><h1>{title}</h1><p>{lead}</p></div>
      {actions}
    </div>
  )
}

export function useAction(refresh: () => void, notify: { success: (m: string) => void; error: (m: string) => void }) {
  const [busy, setBusy] = useState(false)
  const run = async (done: string, call: () => Promise<unknown>) => {
    setBusy(true)
    try {
      await call()
      notify.success(done)
      refresh()
    } catch (error) {
      notify.error(error instanceof Error ? error.message : String(error))
    } finally {
      setBusy(false)
    }
  }
  return { busy, run }
}
