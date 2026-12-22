import { ArrowDown, ArrowUp, Download } from 'lucide-react'
import type { ReactNode } from 'react'
import { saveCsv } from '@/lib/api'
import { full, type Unit } from '@/lib/format'
import { cn } from '@/lib/utils'
import { Button } from './ui/primitives'

export interface Column<R> { key: string; label: string; unit?: Unit; render?: (row: R) => ReactNode; align?: 'left' | 'right'; sortable?: boolean }

const text = (v: unknown, unit?: Unit) => (v === null || v === undefined || v === '' ? '–' : typeof v === 'number' && unit ? full(v, unit) : typeof v === 'boolean' ? (v ? 'yes' : 'no') : String(v))

export function DataTable<R extends object>({ columns, rows, caption, sort, onSort, onRow, rowLabel, className }: {
  columns: Column<R>[]; rows: R[]; caption: string; sort?: { key: string; descending: boolean }; onSort?: (key: string) => void
  /** Makes the first cell a button, so drill-down works with the keyboard too. */
  onRow?: (row: R) => void; rowLabel?: (row: R) => string; className?: string
}) {
  const right = (c: Column<R>) => (c.align ?? (c.unit ? 'right' : 'left')) === 'right'
  return (
    <div className={cn('overflow-x-auto', className)} tabIndex={0} role="region" aria-label={caption}>
      <table className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-line">
            {columns.map((c) => {
              const active = sort?.key === c.key
              return (
                <th key={c.key} scope="col" aria-sort={active ? (sort.descending ? 'descending' : 'ascending') : undefined} className={cn('whitespace-nowrap px-3 py-2 text-xs font-medium text-muted', right(c) ? 'text-right' : 'text-left')}>
                  {onSort && c.sortable !== false
                    ? <button type="button" onClick={() => onSort(c.key)} className="inline-flex items-center gap-1 hover:text-ink">{c.label}{active && (sort.descending ? <ArrowDown className="size-3" /> : <ArrowUp className="size-3" />)}</button>
                    : c.label}
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-line/60 last:border-0 hover:bg-raised/60">
              {columns.map((c, j) => {
                const content = c.render ? c.render(r) : text((r as Record<string, unknown>)[c.key], c.unit)
                return (
                  <td key={c.key} className={cn('px-3 py-2 align-top', right(c) ? 'whitespace-nowrap text-right tabular-nums' : 'text-left')}>
                    {j === 0 && onRow ? <button type="button" onClick={() => onRow(r)} aria-label={rowLabel?.(r)} className="text-left font-medium text-brand hover:underline">{content}</button> : content}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export const CsvButton = ({ name, columns, rows }: { name: string; columns: string[]; rows: object[] }) => (
  <Button size="sm" variant="ghost" onClick={() => saveCsv(name, columns, rows as Record<string, unknown>[])} aria-label={`Download ${name} as CSV`}><Download /><span className="max-sm:hidden">CSV</span></Button>
)
