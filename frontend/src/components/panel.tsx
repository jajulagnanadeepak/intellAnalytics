import type { UseQueryResult } from '@tanstack/react-query'
import { BarChart3, Info, Table2 } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { cn } from '@/lib/utils'
import { Await } from './states'
import { type Column, CsvButton, DataTable } from './table'
import { Button, Card, Tip } from './ui/primitives'

export function Panel({ title, hint, action, children, className, footer }: { title: string; hint?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; footer?: ReactNode }) {
  return (
    <Card className={cn('flex flex-col', className)}>
      <header className="flex flex-wrap items-center justify-between gap-2 px-4 pt-4 sm:px-5">
        <h2 className="flex items-center gap-1.5 text-sm font-semibold">
          {title}
          {hint && <Tip text={hint}><button type="button" aria-label={`About: ${title}`} className="text-muted hover:text-ink"><Info className="size-3.5" /></button></Tip>}
        </h2>
        {action && <div className="flex flex-wrap items-center gap-1.5">{action}</div>}
      </header>
      <div className="min-w-0 flex-1 p-4 sm:px-5">{children}</div>
      {footer && <footer className="border-t border-line px-4 py-2.5 text-xs text-muted sm:px-5">{footer}</footer>}
    </Card>
  )
}

/** A chart with its data as a table and as CSV. */
export function ChartPanel<T, R extends object>({ query, rows: toRows, columns, chart, title, name, onRow, rowLabel, action, ...rest }: {
  query: UseQueryResult<T>; rows: (d: T) => R[]; columns: Column<R>[]; chart: (rows: R[], d: T) => ReactNode; title: string; name: string; hint?: ReactNode; className?: string; footer?: ReactNode
  onRow?: (r: R) => void; rowLabel?: (r: R) => string; action?: ReactNode
}) {
  const [asTable, setTable] = useState(false)
  const rows = query.data === undefined ? [] : toRows(query.data)
  return (
    <Panel title={title} {...rest} action={<>
      {action}
      <Button size="sm" variant="ghost" aria-pressed={asTable} onClick={() => setTable(!asTable)} aria-label={asTable ? `Show ${title} as chart` : `Show ${title} as table`}>
        {asTable ? <BarChart3 /> : <Table2 />}<span className="max-sm:hidden">{asTable ? 'Chart' : 'Table'}</span>
      </Button>
      {rows.length > 0 && <CsvButton name={name} columns={columns.map((c) => c.key)} rows={rows} />}
    </>}>
      <Await query={query} empty={() => rows.length === 0}>
        {(d) => asTable ? <DataTable columns={columns} rows={rows} caption={title} onRow={onRow} rowLabel={rowLabel} className="max-h-96" /> : chart(rows, d)}
      </Await>
    </Panel>
  )
}

export const Stat = ({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: 'good' | 'bad' | 'warn' }) => (
  <Card className="p-4">
    <p className="text-xs font-medium text-muted">{label}</p>
    <p className={cn('mt-1 text-xl font-semibold tabular-nums', tone === 'good' && 'text-good', tone === 'bad' && 'text-bad', tone === 'warn' && 'text-warn')}>{value}</p>
    {sub && <p className="mt-1 text-xs text-muted">{sub}</p>}
  </Card>
)

export const PageHeader = ({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) => (
  <div className="flex flex-wrap items-end justify-between gap-3">
    <div className="max-w-3xl">
      <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">{title}</h1>
      {children && <p className="mt-1 text-sm text-muted">{children}</p>}
    </div>
    {action && <div className="flex flex-wrap gap-2">{action}</div>}
  </div>
)
