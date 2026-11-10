import type { Row, UserId } from '../api'

export type MonthStatus = {
  month_key: number; plan_approved: boolean; simulated: boolean; loaded: boolean
  snapshot: boolean; payout_approved: boolean; paid: boolean
}

export type TabProps = { month: number; version: number; refresh: () => void; user: UserId; status: MonthStatus }

export type MonthOverview = { snapshots: Row[]; policies: Row[]; runs: Row[]; plans: Row[]; log: Row[] }

export const SEGMENT_ORDER = ['NEW', 'T1', 'T2', 'T3']
