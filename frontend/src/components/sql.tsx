import { Check, Copy } from 'lucide-react'
import { useState } from 'react'
import { compact, num } from '@/lib/format'
import { CsvButton, DataTable } from './table'
import { Button } from './ui/primitives'

export function SqlCode({ sql }: { sql: string }) {
  const [copied, setCopied] = useState(false)
  const copy = () => navigator.clipboard.writeText(sql).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500) }, () => undefined)
  return (
    <div className="relative">
      <pre tabIndex={0} aria-label="SQL query" className="max-h-80 overflow-auto rounded-lg border border-line bg-bg p-3 pr-12 font-mono text-xs leading-relaxed">{sql}</pre>
      <Button variant="ghost" size="icon" className="absolute right-1 top-1" onClick={() => void copy()} aria-label={copied ? 'Copied' : 'Copy SQL'}>{copied ? <Check /> : <Copy />}</Button>
    </div>
  )
}

const cell = (v: unknown) => (v === null || v === undefined ? '–' : typeof v === 'number' ? (Number.isInteger(v) ? num(v) : Math.abs(v) >= 1e6 ? compact(v) : num(v, 2)) : typeof v === 'object' ? JSON.stringify(v) : String(v))
export function ResultTable({ columns, rows, truncated, name }: { columns: string[]; rows: Record<string, unknown>[]; truncated: boolean; name: string }) {
  return (
    <div>
      <div className="mb-1 flex items-center justify-between text-xs text-muted">
        <span>{num(rows.length)} rows{truncated && ', cut off at the row limit'}</span>{rows.length > 0 && <CsvButton name={name} columns={columns} rows={rows} />}
      </div>
      {rows.length === 0 ? <p className="py-6 text-center text-sm text-muted">The query returned no rows.</p>
        : <DataTable className="max-h-[28rem] rounded-lg border border-line" caption="Query result" rows={rows} columns={columns.map((c) => ({ key: c, label: c, align: typeof rows[0]![c] === 'number' ? 'right' as const : 'left' as const, render: (r: Record<string, unknown>) => cell(r[c]) }))} />}
    </div>
  )
}
