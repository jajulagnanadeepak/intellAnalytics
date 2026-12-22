import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, Trash2 } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { toast } from 'sonner'
import { PageHeader, Panel } from '@/components/panel'
import { Rich } from '@/components/rich'
import { Await } from '@/components/states'
import { DataTable } from '@/components/table'
import { Button, Field, Select } from '@/components/ui/primitives'
import { download, get, send } from '@/lib/api'
import { hourLabel, moment } from '@/lib/format'
import { useAnalysis } from '@/lib/queries'
import type { Report, ReportBlock, Schedule } from '@/lib/types'
import { cn } from '@/lib/utils'

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

function Block({ b }: { b: ReportBlock }) {
  if (b.type === 'heading') return <h3 className="pt-3 text-sm font-semibold text-brand">{b.text}</h3>
  if (b.type === 'paragraph') return <p><Rich text={b.text} /></p>
  if (b.type === 'bullets') {
    const L = b.numbered ? 'ol' : 'ul'
    return <L className={cn('space-y-1.5 pl-5', b.numbered ? 'list-decimal' : 'list-disc')}>{b.items.map((i) => <li key={i}><Rich text={i} /></li>)}</L>
  }
  return (
    <div>{b.title && <h3 className="pb-1 pt-3 text-sm font-semibold text-brand">{b.title}</h3>}
      <DataTable caption={b.title || 'Table'} rows={b.rows.map((r) => Object.fromEntries(r.map((v, i) => [`c${i}`, v])))} columns={b.columns.map((c, i) => ({ key: `c${i}`, label: c, render: (r: Record<string, unknown>) => String(r[`c${i}`] ?? '–') }))} /></div>
  )
}

function Schedules({ reports }: { reports: { key: string; title: string }[] }) {
  const client = useQueryClient()
  const q = useQuery({ queryKey: ['schedules'], queryFn: () => get<Schedule[]>('/schedules') })
  const act = (work: Promise<unknown>, done: string) => work.then(() => { void client.invalidateQueries({ queryKey: ['schedules'] }); toast.success(done) }, (e: Error) => toast.error(e.message))
  const add = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    void act(send('POST', '/schedules', { report_key: f.get('report'), file_format: f.get('format'), weekday: Number(f.get('weekday')), hour_ist: Number(f.get('hour')) }), 'Schedule added')
  }
  return (
    <Panel title="Weekly schedules" footer="Scheduled reports are written to the server's report folder by a scheduled job (see the deployment guide). They are not sent by email.">
      <form onSubmit={add} className="grid items-end gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Field label="Report"><Select name="report">{reports.map((r) => <option key={r.key} value={r.key}>{r.title}</option>)}</Select></Field>
        <Field label="Format"><Select name="format"><option value="pdf">PDF</option><option value="csv">CSV</option></Select></Field>
        <Field label="Day"><Select name="weekday">{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</Select></Field>
        <Field label="Hour (IST)"><Select name="hour" defaultValue={8}>{Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{hourLabel(h)}</option>)}</Select></Field>
        <Button type="submit" variant="primary">Add schedule</Button>
      </form>
      <Await query={q} className="mt-4 h-20">
        {(rows) => rows.length === 0 ? <p className="mt-4 text-sm text-muted">No schedules yet.</p> : (
          <DataTable className="mt-4" caption="Schedules" rows={rows} columns={[
            { key: 'report', label: 'Report', render: (s) => reports.find((r) => r.key === s.report_key)?.title ?? s.report_key }, { key: 'file_format', label: 'Format', render: (s) => s.file_format.toUpperCase() }, { key: 'when', label: 'When', render: (s) => `${DAYS[s.weekday]}, ${hourLabel(s.hour_ist)}` },
            { key: 'next', label: 'Next', render: (s) => moment(s.next_run_at) }, { key: 'last', label: 'Last', render: (s) => (s.last_run_at ? moment(s.last_run_at) : 'not yet') },
            { key: 'x', label: '', align: 'right', render: (s) => <Button size="icon" variant="ghost" aria-label="Delete schedule" onClick={() => void act(send('DELETE', `/schedules/${s.id}`), 'Schedule deleted')}><Trash2 /></Button> },
          ]} />
        )}
      </Await>
    </Panel>
  )
}

export default function Reports() {
  const list = useAnalysis<{ key: string; title: string; description: string }[]>('/reports')
  const [key, setKey] = useState('cfo-memo')
  const [busy, setBusy] = useState('')
  const report = useAnalysis<Report>(`/reports/${key}`)
  const save = async (format: 'pdf' | 'csv') => {
    setBusy(format)
    await download(`/reports/${key}/download`, { format }).then(() => toast.success(`${format.toUpperCase()} downloaded`), (e: Error) => toast.error(e.message))
    setBusy('')
  }
  return (
    <>
      <PageHeader title="Reports and CFO Memo">Built from the current data each time you open or download one.</PageHeader>
      <Await query={list} className="h-32">
        {(reports) => (
          <div className="space-y-5">
            <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {reports.map((r) => (
                <li key={r.key}><button type="button" aria-pressed={key === r.key} onClick={() => setKey(r.key)} className={cn('h-full w-full rounded-xl border border-line bg-surface p-4 text-left hover:border-brand/60', key === r.key && 'border-brand bg-brand/5')}>
                  <span className="block text-sm font-medium">{r.title}</span><span className="mt-1 block text-xs text-muted">{r.description}</span></button></li>
              ))}
            </ul>
            <Panel title={reports.find((r) => r.key === key)?.title ?? ''} action={<>
              <Button size="sm" variant="primary" disabled={!!busy} onClick={() => void save('pdf')}><Download />{busy === 'pdf' ? 'Preparing' : 'PDF'}</Button><Button size="sm" disabled={!!busy} onClick={() => void save('csv')}><Download />{busy === 'csv' ? 'Preparing' : 'CSV'}</Button></>}>
              <Await query={report} className="h-96">
                {(r) => <div className="max-w-4xl space-y-3 text-sm"><p className="text-xs text-muted">Reporting period: {r.reporting_period}. Data refreshed: {moment(r.data_refreshed_at)}.</p>{r.blocks.map((b, i) => <Block key={i} b={b} />)}<p className="border-t border-line pt-3 text-xs text-muted"><b>Method.</b> {r.methodology}</p></div>}
              </Await>
            </Panel>
            <Schedules reports={reports} />
          </div>
        )}
      </Await>
    </>
  )
}
