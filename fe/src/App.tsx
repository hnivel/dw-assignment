import { useEffect, useState } from 'react'
import { Select } from 'antd'
import { api, setUser, type Row } from './api'
import { monthName } from './format'
import { DataTab } from './tabs/DataTab'
import { PayoutTab } from './tabs/PayoutTab'
import { ExposureTab } from './tabs/ExposureTab'
import { AnalyticsTab } from './tabs/AnalyticsTab'

type Month = { month_key: number; payout_approved: boolean }

const STEPS = [
  { key: 'data', title: 'Month data', hint: 'Freeze inputs, run checks', Page: DataTab },
  { key: 'payout', title: 'Creator payouts', hint: 'Rates, top-ups, approval', Page: PayoutTab },
  { key: 'exposure', title: 'Traffic plan', hint: 'Share for new creators', Page: ExposureTab },
  { key: 'analytics', title: 'Insights', hint: 'Trends and monitoring', Page: AnalyticsTab },
]

const ROLE: Record<string, string> = {
  ANALYST: 'Analyst', HEAD_OF_ECOSYSTEM: 'Head of Creator Ecosystem', FINANCE_CONTROLLER: 'Finance Controller',
}

export default function App() {
  const [users, setUsers] = useState<Row[]>([])
  const [user, setCurrentUser] = useState('analyst')
  const [months, setMonths] = useState<Month[]>([])
  const [month, setMonth] = useState<number>()
  const [step, setStepState] = useState(() => STEPS.find((s) => `#${s.key}` === window.location.hash)?.key ?? 'data')
  const setStep = (key: string) => { window.location.hash = key; setStepState(key) }
  const [version, setVersion] = useState(0)
  const refresh = () => setVersion((v) => v + 1)

  useEffect(() => { api.get('/api/users').then(setUsers) }, [])
  useEffect(() => {
    api.get<Month[]>('/api/months').then((list) => {
      setMonths(list)
      setMonth((current) => current ?? list[list.length - 1]?.month_key)
    })
  }, [version])

  const changeUser = (id: string) => { setUser(id); setCurrentUser(id) }
  const current = STEPS.find((s) => s.key === step)!
  const monthInfo = months.find((m) => m.month_key === month)

  return (
    <div className="shell">
      <aside className="rail">
        <div className="brand">Creator Fund Desk<small>Monthly allocation</small></div>
        <ol className="steps">
          {STEPS.map((s, i) => (
            <li key={s.key}>
              <button className={s.key === step ? 'active' : undefined} onClick={() => setStep(s.key)}>
                <span className="idx">0{i + 1}</span>
                <span>{s.title}</span>
                <span className="hint">{s.hint}</span>
              </button>
            </li>
          ))}
        </ol>
        <div className="rail-foot">
          Payouts are approved by the Head of Creator Ecosystem. Finance can reject a run before payment.
        </div>
      </aside>

      <div>
        <header className="topbar">
          <div className="period">
            <span className="label">Period</span>
            <Select variant="borderless" style={{ width: 200, fontWeight: 600 }} value={month} onChange={setMonth}
              options={months.map((m) => ({ value: m.month_key, label: monthName(m.month_key) }))} />
            {monthInfo && (
              <span className={`pill ${monthInfo.payout_approved ? 'approved' : ''}`}>
                {monthInfo.payout_approved ? 'Payout approved' : 'Open'}
              </span>
            )}
          </div>
          <div className="period">
            <span className="label">Signed in as</span>
            <Select style={{ width: 300 }} value={user} onChange={changeUser}
              options={users.map((u) => ({ value: String(u.user_id), label: `${String(u.display_name).split(' (')[0]} · ${ROLE[String(u.role)]}` }))} />
          </div>
        </header>
        <main className="page" key={`${step}-${month}`}>
          {month && <current.Page month={month} version={version} refresh={refresh} />}
        </main>
      </div>
    </div>
  )
}
