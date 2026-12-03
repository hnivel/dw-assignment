import { createContext, useContext, useState, type ReactNode } from 'react'
import { Button, Col, Form, Input, InputNumber, Modal, Row as GridRow, Select, Space, type FormInstance } from 'antd'
import { decide, type Row, type UserId } from './api'
import type { MonthStatus } from './tabs/types'
import { BUDGET_POLICY, CATEGORIES, D_MIN, PAYOUT_RULES, RESULT, SEGMENTS, STATUS, TIER_BAND_COLUMNS, TIERS, type PolicyField } from './format'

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

export type Kpi = { label: string; value: string; note?: ReactNode; tone?: 'good' | 'bad' | 'warn' }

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

export const MonthStatusContext = createContext<MonthStatus | undefined>(undefined)

export function DecisionButtons({ kind, item, user, run }: { kind: 'runs' | 'plans'; item: Row; user: UserId; run: Run }) {
  const month = useContext(MonthStatusContext)
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState('')
  const feasible = item.solver_status !== 'INFEASIBLE'
  const id = item[kind === 'runs' ? 'run_id' : 'plan_id']
  const open = item.status === 'SUBMITTED' || (item.status === 'DRAFT' && feasible)
  if (open && month?.paid) return <span className="muted">Month closed</span>
  const otherApproved = open && (kind === 'runs' ? month?.payout_approved : month?.plan_approved)
  const approvedNote = <span className="muted">Another {kind === 'runs' ? 'run' : 'plan'} is approved for this month</span>
  if (otherApproved && !(item.status === 'SUBMITTED' && user === 'approver')) return approvedNote
  if (item.status === 'DRAFT' && feasible && user === 'analyst')
    return <Button size="small" onClick={() => run('Sent for approval', () => decide(kind, id, 'submit'))}>Submit for approval</Button>
  if (item.status === 'SUBMITTED' && user === 'approver')
    return (
      <Space size={6}>
        {otherApproved
          ? approvedNote
          : <Button size="small" type="primary" onClick={() => run('Approved', () => decide(kind, id, 'approve'))}>Approve</Button>}
        <Button size="small" onClick={() => setRejecting(true)}>Reject</Button>
        <Modal title={`Reject ${String(id)}`} open={rejecting} okText="Reject" okButtonProps={{ danger: true, disabled: !reason.trim() }}
          onCancel={() => setRejecting(false)}
          onOk={() => { setRejecting(false); run('Rejected', () => decide(kind, id, 'reject', reason.trim())) }}>
          <Input.TextArea rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Reason for the rejection (required)" />
        </Modal>
      </Space>
    )
  if (item.status === 'SUBMITTED') return <span className="muted">Waiting for Minh (Approver)</span>
  if (item.status === 'DRAFT' && feasible) return <span className="muted">Lan (Analyst) can submit</span>
  return null
}

function PolicyInputs({ fields, span }: { fields: PolicyField[]; span: number }) {
  return (
    <GridRow gutter={16} align="bottom">
      {fields.map((f) => (
        <Col span={span} key={f.key}>
          <Form.Item name={f.key} label={f.title} rules={[{ required: true, message: 'Required' }]} style={{ marginBottom: 14 }}>
            {f.percent
              ? <InputNumber style={{ width: '100%' }} step={f.step} min={f.min ?? 0} max={f.max ?? 100} addonAfter="%" className="num" />
              : <InputNumber<number> style={{ width: '100%' }} step={f.step} min={0} className="num"
                  formatter={(v) => `${v}`.replace(/\B(?=(\d{3})+(?!\d))/g, ',')} parser={(v) => Number(`${v}`.replace(/,/g, ''))} />}
          </Form.Item>
        </Col>
      ))}
    </GridRow>
  )
}

const CATEGORY_OPTIONS = Object.entries(CATEGORIES).map(([value, label]) => ({ value, label }))

function CategoryRuleInputs() {
  return (
    <Form.List name="category_rules">
      {(fields, { add, remove }) => (
        <>
          <div className="sub" style={{ marginBottom: 8 }}>The rate of a category is kept at least a multiple of another category's rate. Leave empty for no priority.</div>
          {fields.map((field) => (
            <Space key={field.key} align="baseline" wrap style={{ marginBottom: 8 }}>
              <Form.Item name={[field.name, 'category']} rules={[{ required: true, message: 'Required' }]} style={{ marginBottom: 0 }}>
                <Select options={CATEGORY_OPTIONS} style={{ width: 150 }} />
              </Form.Item>
              <span>at least</span>
              <Form.Item name={[field.name, 'ratio']} rules={[{ required: true, message: 'Required' }]} style={{ marginBottom: 0 }}>
                <InputNumber min={0.01} step={0.1} style={{ width: 90 }} addonAfter="×" className="num" />
              </Form.Item>
              <Form.Item name={[field.name, 'reference']} rules={[{ required: true, message: 'Required' },
                ({ getFieldValue }) => ({ validator: (_, v) => v && v === getFieldValue(['category_rules', field.name, 'category'])
                  ? Promise.reject(new Error('Choose another category')) : Promise.resolve() })]} style={{ marginBottom: 0 }}>
                <Select options={CATEGORY_OPTIONS} style={{ width: 150 }} />
              </Form.Item>
              <Button type="link" onClick={() => remove(field.name)}>Remove</Button>
            </Space>
          ))}
          <Button type="dashed" onClick={() => add({ category: 'TECH', reference: 'GENERAL', ratio: 1.1 })}>+ Add priority rule</Button>
        </>
      )}
    </Form.List>
  )
}

function TierBandInputs() {
  return (
    <table className="band-table">
      <thead><tr><th />{TIER_BAND_COLUMNS.map((c) => <th key={c.prefix}>{c.title}</th>)}</tr></thead>
      <tbody>
        {TIERS.map((t) => (
          <tr key={t}>
            <td>{SEGMENTS[t]}</td>
            {TIER_BAND_COLUMNS.map((c) => (
              <td key={c.prefix}>
                <Form.Item name={`${c.prefix}_${t.toLowerCase()}`} rules={[{ required: true, message: 'Required' }]} style={{ marginBottom: 8 }}>
                  <InputNumber style={{ width: '100%' }} step={c.step} min={c.min ?? 0} max={c.max ?? 100} addonAfter="%" className="num" />
                </Form.Item>
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function PolicyGroup({ title, sub, children }: { title: string; sub: string; children: ReactNode }) {
  return (
    <div className="policy-group">
      <h3>{title}</h3>
      <div className="sub">{sub}</div>
      {children}
    </div>
  )
}

export function PolicyEditor({ form, disabled }: { form: FormInstance; disabled: boolean }) {
  return (
    <Form form={form} layout="vertical" requiredMark={false} disabled={disabled} className="policy-editor">
      <div>
        <PolicyGroup title="Budget and floor" sub="Used by both the Plan and the Payouts">
          <PolicyInputs fields={BUDGET_POLICY} span={8} />
        </PolicyGroup>
        <PolicyGroup title="Traffic plan" sub="Used by the Plan">
          <PolicyInputs fields={[D_MIN]} span={16} />
          <TierBandInputs />
        </PolicyGroup>
      </div>
      <PolicyGroup title="Payout rules" sub="Used by the Payouts">
        <PolicyInputs fields={PAYOUT_RULES} span={12} />
        <CategoryRuleInputs />
      </PolicyGroup>
    </Form>
  )
}
