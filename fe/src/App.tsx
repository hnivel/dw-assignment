import { useEffect, useState, type ComponentType } from 'react'
import { Select } from 'antd'
import { api, getUser, setUser, type Row, type UserId } from './api'
import { monthName } from './format'
import { PlanTab } from './tabs/PlanTab'
import { RecommenderTab } from './tabs/RecommenderTab'
import { DataTab } from './tabs/DataTab'
import { PayoutTab } from './tabs/PayoutTab'
import { ReviewTab } from './tabs/ReviewTab'
import { ModelsTab } from './tabs/ModelsTab'
import { MonthStatusContext } from './ui'
import type { MonthStatus, TabProps } from './tabs/types'

type Page = { key: string; title: string; Page: ComponentType<TabProps> }
type Step = { idx: string; title: string; pages: Page[] }

const STEPS: Step[] = [
  { idx: '01', title: 'Plan', pages: [{ key: 'plan', title: 'Plan', Page: PlanTab }] },
  { idx: '02', title: 'Recommender', pages: [{ key: 'recommender', title: 'Recommender', Page: RecommenderTab }] },
  {
    idx: '03', title: 'Pay', pages: [
      { key: 'pay-data', title: 'Month data', Page: DataTab },
      { key: 'pay-payouts', title: 'Payouts', Page: PayoutTab },
    ],
  },
  { idx: '04', title: 'Review', pages: [{ key: 'review', title: 'Review', Page: ReviewTab }] },
]
const MODELS: Page = { key: 'models', title: 'Models', Page: ModelsTab }
const PAGES = [...STEPS.flatMap((s) => s.pages), MODELS]

const CHIPS: [keyof MonthStatus, string][] = [
  ['plan_approved', 'Plan approved'], ['simulated', 'Month run'], ['loaded', 'Data loaded'],
  ['payout_approved', 'Payout approved'], ['paid', 'Paid'],
]

const monthMark = (m: MonthStatus) => (m.paid ? 'Paid' : m.payout_approved ? 'Payout approved' : 'Open')

const ROLE: Record<string, string> = { ANALYST: 'Analyst', APPROVER: 'Approver', FINANCE: 'Finance' }

const pageFromHash = () => PAGES.find((p) => `#${p.key}` === window.location.hash) ?? PAGES[0]

export default function App() {
  const [users, setUsers] = useState<Row[]>([])
  const [user, setCurrentUser] = useState<UserId>(getUser)
  const [months, setMonths] = useState<MonthStatus[]>([])
  const [month, setMonth] = useState<number>()
  const [page, setPage] = useState(pageFromHash)
  const [version, setVersion] = useState(0)
  const refresh = () => setVersion((v) => v + 1)

  useEffect(() => {
    const onHash = () => setPage(pageFromHash())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  useEffect(() => { api.get('/api/users').then(setUsers) }, [])
  useEffect(() => {
    api.get<MonthStatus[]>('/api/months').then((list) => {
      setMonths(list)
      setMonth((current) => current ?? list.find((m) => !m.paid)?.month_key ?? list[list.length - 1]?.month_key)
    })
  }, [version])

  const go = (key: string) => { window.location.hash = key }
  const changeUser = (id: UserId) => { setUser(id); setCurrentUser(id) }
  const status = months.find((m) => m.month_key === month)

  return (
    <div className="shell">
      <aside className="rail">
        <div className="brand">Creator Fund Desk</div>
        <nav>
          <ul className="nav">
            {STEPS.map((s) => (
              <li key={s.idx}>
                <button className={s.pages.includes(page) && s.pages.length === 1 ? 'active' : undefined} onClick={() => go(s.pages[0].key)}>
                  <span className="idx">{s.idx}</span>
                  <span>{s.title}</span>
                </button>
                {s.pages.length > 1 && (
                  <ul className="nav sub">
                    {s.pages.map((p) => (
                      <li key={p.key}>
                        <button className={p === page ? 'active' : undefined} onClick={() => go(p.key)}>{p.title}</button>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
          <div className="nav-divider" />
          <ul className="nav">
            <li>
              <button className={page === MODELS ? 'active' : undefined} onClick={() => go(MODELS.key)}>
                <span className="idx" />
                <span>Models</span>
              </button>
            </li>
          </ul>
        </nav>
      </aside>

      <div>
        <header className="topbar">
          <div className="group">
            <Select variant="borderless" style={{ width: 170, fontWeight: 500, fontSize: 15 }} value={month} onChange={setMonth}
              popupMatchSelectWidth={260} optionLabelProp="title"
              options={months.map((m) => ({ value: m.month_key, title: monthName(m.month_key), label: (
                <span style={{ display: 'flex', justifyContent: 'space-between' }}>
                  {monthName(m.month_key)}<span className={`chip ${m.paid ? 'done' : ''}`}>{monthMark(m)}</span>
                </span>
              ) }))} />
            {status && (
              <div className="chips">
                {CHIPS.map(([key, title]) => <span key={key} className={`chip ${status[key] ? 'done' : ''}`}>{title}</span>)}
              </div>
            )}
          </div>
          <div className="group">
            <span className="label">Signed in as</span>
            <Select style={{ width: 200 }} value={user} onChange={changeUser}
              options={users.map((u) => ({ value: String(u.user_id), label: `${String(u.display_name).split(' (')[0]} · ${ROLE[String(u.role)] ?? u.role}` }))} />
          </div>
        </header>
        <main className="page" key={`${page.key}-${month}-${user}`}>
          <MonthStatusContext.Provider value={status}>
            {month && status && <page.Page month={month} version={version} refresh={refresh} user={user} status={status} />}
          </MonthStatusContext.Provider>
        </main>
      </div>
    </div>
  )
}
