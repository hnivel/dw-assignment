import { Table } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import type { ReactNode } from 'react'
import type { Row } from './api'
import { format, isNumeric, kindOf, label, type Kind } from './format'

export type Column = string | { key: string; title?: string; kind?: Kind; render?: (row: Row) => ReactNode }

type Props = {
  rows: Row[]
  columns: Column[]
  onRowClick?: (row: Row) => void
  pageSize?: number
  empty?: string
}

export function DataTable({ rows, columns, onRowClick, pageSize = 12, empty = 'Nothing yet' }: Props) {
  const cols: ColumnsType<Row> = columns.map((c) => {
    const spec = typeof c === 'string' ? { key: c } : c
    const kind = spec.kind ?? kindOf(spec.key)
    const numeric = isNumeric(kind)
    return {
      title: spec.title ?? label(spec.key),
      key: spec.key,
      align: numeric ? 'right' : 'left',
      render: (_: unknown, row: Row) =>
        spec.render ? spec.render(row) : <span className={numeric ? 'num' : undefined}>{format(row[spec.key], kind)}</span>,
    }
  })
  return (
    <Table
      size="middle"
      rowKey={(_, index) => String(index)}
      dataSource={rows}
      columns={cols}
      locale={{ emptyText: <span className="muted">{empty}</span> }}
      pagination={rows.length > pageSize ? { pageSize, showSizeChanger: false } : false}
      scroll={{ x: 'max-content' }}
      rowClassName={onRowClick ? 'row-clickable' : undefined}
      onRow={onRowClick ? (row) => ({ onClick: () => onRowClick(row) }) : undefined}
    />
  )
}
