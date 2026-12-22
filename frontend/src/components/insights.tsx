import { AlertOctagon, AlertTriangle, CheckCircle2, CircleDashed } from 'lucide-react'
import { useState } from 'react'
import { day, full, titleCase } from '@/lib/format'
import { useAnalysis } from '@/lib/queries'
import type { Anomaly, Insight } from '@/lib/types'
import { Panel } from './panel'
import { Await } from './states'
import { DataTable } from './table'
import { Badge, Dialog, type Tone } from './ui/primitives'

const SEVERITY = { critical: { icon: AlertOctagon, tone: 'bad', label: 'Critical' }, warning: { icon: AlertTriangle, tone: 'warn', label: 'Warning' }, clear: { icon: CheckCircle2, tone: 'good', label: 'Nothing found' }, skipped: { icon: CircleDashed, tone: 'neutral', label: 'Not enough data' } } as const
const EVIDENCE: Record<Insight['evidence'], { label: string; tone: Tone }> = {
  observed: { label: 'Observed', tone: 'neutral' }, causal: { label: 'Causal: randomised test', tone: 'brand' }, correlation: { label: 'Correlation, cause not proven', tone: 'warn' },
}

export function InsightsPanel({ className }: { className?: string }) {
  const query = useAnalysis<Insight[]>('/insights/detected')
  const [open, setOpen] = useState<Insight | null>(null)
  return (
    <Panel title="Automated checks" className={className} hint="Rules that run over all data since launch. They do not follow the filters." footer="Checks use all data since launch. Select one for evidence and actions.">
      <Await query={query} className="h-40">
        {(items) => (
          <ul className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
            {items.map((i) => {
              const { icon: Icon, tone, label } = SEVERITY[i.severity]
              return (
                <li key={i.key}>
                  <button type="button" onClick={() => setOpen(i)} className="flex h-full w-full flex-col items-start gap-1.5 rounded-lg border border-line p-3 text-left hover:border-brand/60">
                    <Badge tone={tone}><Icon aria-hidden />{label}</Badge>
                    <span className="font-medium">{i.title}</span>
                    <span className="text-sm text-muted">{i.what}</span>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </Await>
      <Dialog open={!!open} onOpenChange={(o) => !o && setOpen(null)} title={open?.title ?? ''} description={open?.what}>
        {open && (
          <div className="space-y-4 text-sm">
            <Badge tone={EVIDENCE[open.evidence].tone}>{EVIDENCE[open.evidence].label}</Badge>
            <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-[9rem_1fr]">
              {([['Where', open.where], ['Magnitude', open.magnitude], ['Possible explanation', open.explanation], ['Recommended action', open.action], ['Evidence', open.evidence_note]] as const)
                .filter(([, v]) => v).map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd>{v}</dd></div>)}
            </dl>
            {open.metrics.length > 0 && <DataTable caption="Supporting metrics" columns={[{ key: 'label', label: 'Supporting metric' }, { key: 'value', label: 'Value', align: 'right' }]} rows={open.metrics} />}
          </div>
        )}
      </Dialog>
    </Panel>
  )
}

export function AnomaliesPanel() {
  const query = useAnalysis<{ anomalies: Anomaly[]; days_checked: number; method: string }>('/insights/anomalies')
  return (
    <Panel title="Unusual days" hint={query.data?.method} footer="A flag is a prompt to look, not proof of a problem. Checks use the whole period and do not follow the filters.">
      <Await query={query} className="h-40">
        {(d) => d.anomalies.length === 0 ? <p className="text-sm text-muted">No unusual day in {d.days_checked} days.</p> : (
          <DataTable caption="Unusual days" rows={d.anomalies} columns={[
            { key: 'date', label: 'Date', render: (a) => day(a.date, true) }, { key: 'period', label: 'Period', render: (a) => titleCase(a.period) }, { key: 'label', label: 'Metric' },
            { key: 'value', label: 'Value', align: 'right', render: (a) => full(a.value, a.unit) }, { key: 'expected', label: 'Usual level', align: 'right', render: (a) => full(a.expected, a.unit) },
            { key: 'direction', label: 'Direction' }, { key: 'z', label: 'Robust z', align: 'right', render: (a) => a.z.toFixed(1) },
          ]} />
        )}
      </Await>
    </Panel>
  )
}
