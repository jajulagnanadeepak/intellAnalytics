import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Loader2, Play, XCircle } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { AuditPanel } from '@/components/audit'
import { PageHeader, Panel, Stat } from '@/components/panel'
import { Await } from '@/components/states'
import { DataTable } from '@/components/table'
import { Badge, Button, Dialog } from '@/components/ui/primitives'
import { get, send } from '@/lib/api'
import { moment, num, titleCase } from '@/lib/format'
import type { PipelineRun, RunDetail } from '@/lib/types'

const seconds = (s: number | null | undefined) => (s == null ? '–' : s >= 60 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${num(s, 1)} s`)
const RunStatus = ({ s }: { s: string }) => s === 'SUCCESS' || s === 'SKIPPED' ? <Badge tone="good"><CheckCircle2 aria-hidden />{s === 'SKIPPED' ? 'Unchanged' : 'Success'}</Badge> : s === 'FAILED' ? <Badge tone="bad"><XCircle aria-hidden />Failed</Badge> : <Badge tone="brand"><Loader2 className="animate-spin" aria-hidden />Running</Badge>

function Details({ id }: { id: number }) {
  const q = useQuery({ queryKey: ['run', id], queryFn: () => get<RunDetail>(`/pipeline/runs/${id}/details`) })
  return (
    <Await query={q}>
      {(d) => (
        <div className="space-y-5 text-sm">
          {d.run.error_message && <div role="alert" className="rounded-lg border border-bad/40 bg-bad/10 p-3"><p className="font-medium text-bad">Error log</p><pre className="mt-1 whitespace-pre-wrap font-mono text-xs">{d.run.error_message}</pre></div>}
          <DataTable caption="Stages" rows={Object.entries(d.run.stages ?? {}).map(([stage, s]) => ({ stage: titleCase(stage), status: s.status, seconds: s.seconds }))} columns={[{ key: 'stage', label: 'Stage' }, { key: 'status', label: 'Status', render: (s) => <RunStatus s={s.status} /> }, { key: 'seconds', label: 'Duration', align: 'right', render: (s) => seconds(s.seconds) }]} />
          <DataTable caption="Files" rows={d.files} columns={[{ key: 'dataset', label: 'File', render: (f) => f.file_name }, { key: 'status', label: 'Ingestion', render: (f) => <RunStatus s={f.status} /> }, { key: 'row_count', label: 'Rows', unit: 'count' }, { key: 'error_count', label: 'Invalid values', unit: 'count' }]} />
          <p>{d.dbt ? `Transformations: ${num(d.dbt.models)} models built, ${num(d.dbt.tests)} tests run, ${d.dbt.failed?.length ?? 0} failed.` : 'No transformation results were stored for this run.'}</p>
          {!!d.dbt?.failed?.length && <ul className="list-disc pl-5">{d.dbt.failed.map((f) => <li key={f.node}>{f.node}: {f.status}</li>)}</ul>}
          {d.rejected_values.length > 0 ? <DataTable caption="Rejected values" rows={d.rejected_values} columns={[{ key: 'dataset', label: 'File' }, { key: 'source_row_number', label: 'Row', unit: 'count' }, { key: 'column_name', label: 'Column' }, { key: 'raw_value', label: 'Value' }, { key: 'message', label: 'Problem' }]} /> : <p className="text-muted">No value failed type validation.</p>}
        </div>
      )}
    </Await>
  )
}

export default function Pipeline() {
  const client = useQueryClient()
  const [open, setOpen] = useState<PipelineRun | null>(null)
  const [confirm, setConfirm] = useState(false)
  const q = useQuery({ queryKey: ['runs'], queryFn: () => get<{ runs: PipelineRun[] }>('/pipeline/runs', { limit: 50 }).then((r) => r.runs), refetchInterval: (s) => (s.state.data?.some((r) => r.status === 'RUNNING') ? 3000 : 30_000), staleTime: 0 })
  const running = q.data?.some((r) => r.status === 'RUNNING') ?? false
  const was = useRef(false)
  useEffect(() => {
    // New results replace the old ones as soon as a run ends.
    if (was.current && !running) { void client.invalidateQueries(); toast.info('Pipeline run finished') }
    was.current = running
  }, [running, client])
  const ok = q.data?.find((r) => r.status === 'SUCCESS')
  const latest = useQuery({ queryKey: ['run', ok?.id], queryFn: () => get<RunDetail>(`/pipeline/runs/${ok!.id}/details`), enabled: !!ok })
  const c = latest.data?.row_counts
  const start = async () => {
    setConfirm(false)
    try {
      await send('POST', '/pipeline/runs')
      toast.success('Pipeline started')
    } catch (e) {
      toast.error((e as Error).message)
    }
    await client.invalidateQueries({ queryKey: ['runs'] })
  }
  return (
    <>
      <PageHeader title="Pipeline Monitoring" action={<Button variant="primary" disabled={running} onClick={() => setConfirm(true)}><Play />{running ? 'Run in progress' : 'Run pipeline'}</Button>}>Loads the raw files, cleans them and rebuilds all metrics.</PageHeader>
      <Await query={q} empty={(r) => !r.length} className="h-96">
        {(runs) => (
          <div className="space-y-5">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label="Latest successful run" value={ok ? `#${ok.id}` : 'none'} sub={moment(ok?.finished_at)} /><Stat label="Records processed" value={num(c?.raw_order_rows)} sub="raw order rows" />
              <Stat label="Records rejected" value={c ? num((c.test_rows_removed ?? 0) + (c.duplicate_rows_removed ?? 0)) : '–'} sub="test orders and duplicates" /><Stat label="Data quality score" value={num(ok?.data_quality_score, 1)} sub={`Took ${seconds(ok?.duration_seconds)}`} />
            </div>
            <Panel title="Run history" hint="Select a run for stages, files and errors.">
              <DataTable caption="Pipeline runs" rows={runs} onRow={setOpen} rowLabel={(r) => `Details of run ${r.id}`} columns={[
                { key: 'id', label: 'Run', render: (r) => `#${r.id}` }, { key: 'status', label: 'Status', render: (r) => <RunStatus s={r.status} /> }, { key: 'started_at', label: 'Started', render: (r) => moment(r.started_at) },
                { key: 'duration', label: 'Duration', align: 'right', render: (r) => seconds(r.duration_seconds) }, { key: 'trigger', label: 'Started by', render: (r) => (r.trigger === 'api' ? 'application' : r.trigger === 'cli' ? 'command line' : r.trigger) }, { key: 'data_quality_score', label: 'Score', align: 'right', render: (r) => num(r.data_quality_score, 1) },
                { key: 'error_message', label: 'Error', render: (r) => <span className="line-clamp-2 max-w-80 text-bad">{r.error_message ?? ''}</span> },
              ]} />
            </Panel>
          </div>
        )}
      </Await>
      <AuditPanel />
      <Dialog open={!!open} onOpenChange={(o) => !o && setOpen(null)} title={`Run #${open?.id ?? ''}`} description={open ? `Started ${moment(open.started_at)}` : undefined}>{open && <Details id={open.id} />}</Dialog>
      <Dialog open={confirm} onOpenChange={setConfirm} title="Run the pipeline?" description="It takes from half a minute to a few minutes. The dashboard keeps showing the current results until the new ones are complete." className="w-[min(30rem,94vw)]">
        <p className="text-sm">Files that have not changed are recognised by their checksum and are not loaded again. Results are replaced, never added, so nothing is counted twice.</p>
        <div className="mt-5 flex justify-end gap-2"><Button onClick={() => setConfirm(false)}>Cancel</Button><Button variant="primary" onClick={() => void start()}>Run pipeline</Button></div>
      </Dialog>
    </>
  )
}
