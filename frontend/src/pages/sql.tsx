import { useMutation } from '@tanstack/react-query'
import { Play } from 'lucide-react'
import { type KeyboardEvent, useState } from 'react'
import { PageHeader, Panel } from '@/components/panel'
import { ResultTable } from '@/components/sql'
import { Await } from '@/components/states'
import { Button, Select } from '@/components/ui/primitives'
import { ApiError, send } from '@/lib/api'
import { num } from '@/lib/format'
import { useAnalysis } from '@/lib/queries'

interface Table { table: string; description: string; columns: { name: string; type: string }[] }
interface Result { sql: string; columns: string[]; rows: Record<string, unknown>[]; truncated: boolean; duration_ms: number }
const START = `select city, period, count(*) as orders, round(sum(gmv), 2) as gmv
from analytics.mart_order_360
where is_since_launch
group by city, period
order by city, period`

export default function SqlExplorer() {
  const [sql, setSql] = useState(START)
  const schema = useAnalysis<Table[]>('/sql/schema')
  const examples = useAnalysis<{ id: number; title: string; sql: string }[]>('/sql/examples')
  const run = useMutation({ mutationFn: () => send<Result>('POST', '/sql/run', { sql }) })
  const keys = (e: KeyboardEvent) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); run.mutate() } }
  const reason = run.error instanceof ApiError ? (run.error.details.error as string | undefined) : undefined
  return (
    <>
      <PageHeader title="SQL Explorer">Read-only access to the cleaned data. One SELECT at a time, at most 10 seconds and 1,000 rows. Every query is logged.</PageHeader>
      <div className="grid gap-5 xl:grid-cols-[1fr_20rem]">
        <div className="min-w-0 space-y-5">
          <Panel title="Query" action={<Select aria-label="Load a business question" className="h-8 w-56 text-xs" value="" onChange={(e) => { const x = examples.data?.find((q) => q.id === Number(e.target.value)); if (x) setSql(x.sql) }}>
            <option value="">Load a business question</option>{examples.data?.map((q) => <option key={q.id} value={q.id}>{q.id}. {q.title}</option>)}</Select>}>
            <textarea aria-label="SQL query" spellCheck={false} value={sql} onChange={(e) => setSql(e.target.value)} onKeyDown={keys} rows={12} className="w-full resize-y rounded-lg border border-line bg-bg p-3 font-mono text-xs leading-relaxed" />
            <div className="mt-3 flex items-center gap-3"><Button variant="primary" disabled={run.isPending || !sql.trim()} onClick={() => run.mutate()}><Play />{run.isPending ? 'Running' : 'Run'}</Button><span className="text-xs text-muted max-sm:hidden">Ctrl or Cmd + Enter</span></div>
          </Panel>
          {(run.data || run.isError) && (
            <Panel title="Result" footer={run.data && !run.isError ? `${num(run.data.duration_ms)} ms` : undefined}>
              {run.isError ? <div role="alert" className="text-sm text-bad"><p>{run.error.message}</p>{reason && <pre className="mt-2 whitespace-pre-wrap font-mono text-xs">{reason}</pre>}</div>
                : <ResultTable columns={run.data!.columns} rows={run.data!.rows} truncated={run.data!.truncated} name="query_result" />}
            </Panel>
          )}
        </div>
        <Panel title="Tables" className="h-fit">
          <Await query={schema}>
            {(tables) => <ul className="space-y-1">{tables.map((t) => (
              <li key={t.table}><details><summary className="rounded px-1 py-1 font-mono text-xs hover:bg-raised">{t.table.replace('analytics.', '')}</summary>
                <p className="px-1 py-1 text-xs text-muted">{t.description}</p>
                <ul className="mb-2 ml-1 border-l border-line pl-3">{t.columns.map((c) => <li key={c.name} className="flex justify-between gap-2 py-0.5 font-mono text-[11px]"><span>{c.name}</span><span className="text-muted">{c.type.toLowerCase()}</span></li>)}</ul></details></li>
            ))}</ul>}
          </Await>
        </Panel>
      </div>
    </>
  )
}
