import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { PageHeader, Panel, Stat } from '@/components/panel'
import { Await } from '@/components/states'
import { CsvButton, DataTable } from '@/components/table'
import { Badge, Dialog } from '@/components/ui/primitives'
import { get } from '@/lib/api'
import { num, pct, titleCase } from '@/lib/format'

interface Issue { issue_number: number; title: string; dataset: string; original_row_count: number; affected_records: number; detection_method: string; cleaning_rule: string; action: string; records_fixed: number; records_removed: number; remaining_records: number; validation_passed: boolean; validation_detail: string }
interface Score { raw: Record<string, number>; cleaned: Record<string, number>; checks_passed: number; checks_total: number; definition: string }
interface Counts { counts: { reconciliation: Record<string, number | boolean | Record<string, number>> } }
type City = { data: { mapping?: { raw_value: string; canonical: string; rows: number }[] } }
type Zone = { data: { raw_utc_rows: number; raw_ist_rows: number; cross_system_pairs: number; cross_system_pairs_agreeing: number; rows_whose_night_flag_changes: number; rows_whose_date_changes: number } }
const useDq = <T,>(path: string) => useQuery({ queryKey: ['dq', path], queryFn: () => get<T>(`/data-quality/${path}`) })

export default function DataQuality() {
  const score = useDq<Score>('score'), issues = useDq<{ issues: Issue[] }>('issues'), counts = useDq<Counts>('cleaned-counts'), zone = useDq<Zone>('timezone'), city = useDq<City>('city-normalization')
  const [open, setOpen] = useState<Issue | null>(null)
  const flow: [string, string][] = [['raw_order_rows', 'Raw rows'], ['test_rows_removed', 'Test orders removed'], ['duplicate_rows_removed', 'Duplicates removed'], ['refund_rows_split', 'Refund rows moved to their own table'], ['cleaned_orders', 'Cleaned orders'], ['cleaned_delivered_orders', 'Of which delivered']]
  return (
    <>
      <PageHeader title="Data Quality Center">What was wrong in the raw data, what was done about it, and the checks that prove it.</PageHeader>
      <Await query={score} className="h-28">
        {(s) => (
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Score before cleaning" value={num(s.raw.score, 1)} sub="of 100" /><Stat label="Score after cleaning" value={num(s.cleaned.score, 1)} tone="good" sub="of 100" />
            <Stat label="Validation checks" value={`${s.checks_passed} of ${s.checks_total}`} tone={s.checks_passed === s.checks_total ? 'good' : 'bad'} sub="passed" /><Stat label="Consistent rows in the raw file" value={pct(100 * (s.raw.consistency ?? 0))} sub="City spelling and time zone" />
          </div>
        )}
      </Await>
      <Panel title="Ten issues investigated" hint="Select an issue to see how it was found and fixed." action={issues.data && <CsvButton name="data_quality_issues" columns={['issue_number', 'title', 'dataset', 'original_row_count', 'affected_records', 'records_fixed', 'records_removed', 'remaining_records', 'action', 'validation_passed']} rows={issues.data.issues} />}>
        <Await query={issues}>
          {(d) => <DataTable caption="Data quality issues" rows={d.issues} onRow={setOpen} rowLabel={(i) => `Details of ${i.title}`} columns={[
            { key: 'title', label: 'Issue' }, { key: 'affected_records', label: 'Affected', unit: 'count' }, { key: 'records_fixed', label: 'Fixed', unit: 'count' }, { key: 'records_removed', label: 'Removed', unit: 'count' }, { key: 'remaining_records', label: 'Remaining rows', unit: 'count' },
            { key: 'validation_passed', label: 'Check', render: (i) => <Badge tone={i.validation_passed ? 'good' : 'bad'}>{i.validation_passed ? 'passed' : 'failed'}</Badge> },
          ]} />}
        </Await>
      </Panel>
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title="From raw rows to cleaned orders" footer="Removed rows are kept in quarantine files. The raw file is never changed.">
          <Await query={counts}>{(c) => <DataTable caption="Row reconciliation" rows={flow.map(([k, label]) => ({ label, rows: Number(c.counts.reconciliation[k]) }))} columns={[{ key: 'label', label: 'Step' }, { key: 'rows', label: 'Rows', unit: 'count' }]} />}</Await>
        </Panel>
        <Panel title="Time zones"><Await query={zone}>{(z) => <DataTable caption="Time zone evidence" rows={[
          { what: 'Raw rows stamped in UTC', rows: z.data.raw_utc_rows }, { what: 'Raw rows in Indian time', rows: z.data.raw_ist_rows }, { what: 'Orders logged by both systems', rows: z.data.cross_system_pairs }, { what: 'Of those, same instant after conversion', rows: z.data.cross_system_pairs_agreeing },
          { what: 'Rows that change between night and day', rows: z.data.rows_whose_night_flag_changes }, { what: 'Rows that change calendar date', rows: z.data.rows_whose_date_changes },
        ]} columns={[{ key: 'what', label: 'Evidence' }, { key: 'rows', label: 'Rows', unit: 'count' }]} />}</Await></Panel>
        {city.data?.data.mapping && <Panel title="City spellings" className="xl:col-span-2"><DataTable caption="City spellings" rows={city.data.data.mapping} columns={[{ key: 'raw_value', label: 'In the raw file', render: (r) => <code className="whitespace-pre font-mono text-xs">"{r.raw_value}"</code> }, { key: 'canonical', label: 'Cleaned' }, { key: 'rows', label: 'Rows', unit: 'count' }]} /></Panel>}
      </div>
      {score.data && <p className="text-xs text-muted">Score: {score.data.definition.split(';')[0]}.</p>}
      <Dialog open={!!open} onOpenChange={(o) => !o && setOpen(null)} title={open?.title ?? ''}>
        {open && <dl className="space-y-4 text-sm">{([['How it was found', open.detection_method], ['Rule applied', open.cleaning_rule], ['Action', titleCase(open.action)], ['Check after cleaning', open.validation_detail]] as const).map(([k, v]) => <div key={k}><dt className="text-xs font-medium text-muted">{k}</dt><dd className="mt-0.5 break-words">{v}</dd></div>)}</dl>}
      </Dialog>
    </>
  )
}
