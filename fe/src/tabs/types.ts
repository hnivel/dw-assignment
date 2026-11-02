import type { Row } from '../api'

export type TabProps = { month: number; version: number; refresh: () => void }

export type MonthOverview = { snapshots: Row[]; policies: Row[]; runs: Row[]; log: Row[] }
