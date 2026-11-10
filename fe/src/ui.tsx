import { useState, type ReactNode } from 'react'
import { Button, Space } from 'antd'
import { decide, type Row, type UserId } from './api'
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
  <span className={`pill ${result === 'INFEASIBLE' ? 'fail' : ''}`}>{RESULT[String(result)] ?? String(result)}</span>

const CHECK_RESULT: Record<string, string> = { PASS: 'Pass', WARN: 'Warning', FAIL: 'Fail' }
export const CheckPill = ({ status }: { status: unknown }) =>
  <span className={`pill ${String(status).toLowerCase()}`}>{CHECK_RESULT[String(status)] ?? String(status)}</span>

export function PageHead({ title, actions }: { title: string; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <h1>{title}</h1>
      {actions && <div className="actions">{actions}</div>}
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

type Run = (done: string, call: () => Promise<unknown>) => Promise<void>

export function DecisionButtons({ kind, item, user, run }: { kind: 'runs' | 'plans'; item: Row; user: UserId; run: Run }) {
  const feasible = item.solver_status !== 'INFEASIBLE'
  const id = item[kind === 'runs' ? 'run_id' : 'plan_id']
  if (item.status === 'DRAFT' && feasible && user === 'analyst')
    return <Button size="small" onClick={() => run('Sent for approval', () => decide(kind, id, 'submit'))}>Submit for approval</Button>
  if (item.status === 'SUBMITTED' && user === 'approver')
    return (
      <Space size={6}>
        <Button size="small" type="primary" onClick={() => run('Approved', () => decide(kind, id, 'approve'))}>Approve</Button>
        <Button size="small" onClick={() => run('Rejected', () => decide(kind, id, 'reject'))}>Reject</Button>
      </Space>
    )
  if (item.status === 'SUBMITTED') return <span className="muted">Waiting for Minh (Approver)</span>
  if (item.status === 'DRAFT' && feasible) return <span className="muted">Lan (Analyst) can submit</span>
  return null
}
