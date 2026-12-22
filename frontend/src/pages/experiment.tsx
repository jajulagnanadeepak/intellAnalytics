import { AlertTriangle, CheckCircle2, XCircle } from 'lucide-react'
import { COLORS, Intervals, Lines } from '@/components/charts'
import { ChartPanel, PageHeader, Panel, Stat } from '@/components/panel'
import { Await } from '@/components/states'
import { DataTable } from '@/components/table'
import { Badge } from '@/components/ui/primitives'
import { inr, num, pct, pValue, signed } from '@/lib/format'
import { useAnalysis } from '@/lib/queries'
import type { Effect, ExperimentResults, ExperimentValidation, Novelty, NoveltyWeek } from '@/lib/types'

export const effectValue = (e: Effect, v: number) => (e.unit === 'share' ? pct(100 * v, 2) : e.unit === 'INR' ? inr(v, 2) : num(v, 4))

/** The only place that turns a test into words. Significance alone decides; an inconclusive result never looks like a win. */
export function verdict(e: Effect): { label: string; tone: 'good' | 'bad' | 'neutral'; interval: 'good' | 'bad' | 'none' } {
  if (!e.significant) return { label: 'Inconclusive', tone: 'neutral', interval: 'none' }
  return e.difference > 0 ? { label: 'Significantly higher', tone: 'good', interval: 'good' } : { label: 'Significantly lower', tone: 'bad', interval: 'bad' }
}

const EffectTable = ({ rows, caption, adjusted }: { rows: Effect[]; caption: string; adjusted?: boolean }) => (
  <DataTable caption={caption} rows={rows} columns={[
    { key: 'metric', label: 'Metric', render: (e) => <span className="block min-w-44">{e.metric}{!e.causal && <span className="block text-xs text-muted">Buyers only: descriptive, not causal</span>}</span> },
    { key: 'treatment', label: 'Free delivery', align: 'right', render: (e) => effectValue(e, e.treatment) },
    { key: 'control', label: 'Control', align: 'right', render: (e) => effectValue(e, e.control) },
    { key: 'lift_pct', label: 'Lift', align: 'right', render: (e) => signed(e.lift_pct) },
    { key: 'ci', label: '95% interval', align: 'right', render: (e) => (e.lift_ci_pct ? `${num(e.lift_ci_pct[0], 1)}% to ${num(e.lift_ci_pct[1], 1)}%` : `${effectValue(e, e.difference_ci[0])} to ${effectValue(e, e.difference_ci[1])}`) },
    { key: 'p', label: adjusted ? 'Adjusted p' : 'p', align: 'right', render: (e) => pValue(adjusted ? e.p_value_holm : e.p_value) },
    { key: 'effect_size', label: 'Effect size', align: 'right', render: (e) => num(e.effect_size, 3) },
    { key: 'verdict', label: 'Result', render: (e) => <Badge tone={verdict(e).tone} className="whitespace-nowrap">{verdict(e).label}</Badge> },
  ]} />
)

/** A week counts as proven only if the test and the interval agree. */
export const weekTone = (w: Pick<NoveltyWeek, 'p_value' | 'lift_ci_pct'>) => (w.p_value >= 0.05 ? 'none' : w.lift_ci_pct[0] > 0 ? 'good' : w.lift_ci_pct[1] < 0 ? 'bad' : 'none')

function Conclusion({ r, n }: { r: ExperimentResults; n: Novelty }) {
  const by = Object.fromEntries(r.results.map((e) => [e.key, e]))
  const orders = by.orders_per_user!, margin = by.margin_per_user!, conv = by.conversion!
  const loses = margin.significant && margin.difference < 0
  const first = n.weeks[0]!, last = n.weeks.at(-1)!
  return (
    <div role="status" className={`flex gap-3 rounded-xl border p-4 text-sm ${loses ? 'border-warn/40 bg-warn/10' : 'border-line bg-surface'}`}>
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
      <div className="space-y-1">
        <p className="font-medium">{orders.significant && orders.difference > 0 ? (loses ? 'More orders, but less money' : 'More orders') : 'No proven effect on orders'}</p>
        <p>Night orders per user: {signed(orders.lift_pct)}. Margin per user before store cost: {signed(margin.lift_pct)}. {conv.significant ? 'The share of users ordering at night changed.' : 'The share of users ordering at night did not measurably change.'}</p>
        <p>The order lift went from {signed(first.lift_pct)} in week 1 to {signed(last.lift_pct)} in week 8{n.trend.verdict === 'declining' ? ', a novelty effect that has worn off' : ''}.</p>
      </div>
    </div>
  )
}

export default function Experiment() {
  const validation = useAnalysis<ExperimentValidation>('/analytics/experiment/validation')
  const results = useAnalysis<ExperimentResults>('/analytics/experiment/results')
  const novelty = useAnalysis<Novelty>('/analytics/experiment/novelty')
  return (
    <>
      <PageHeader title="Experimentation Studio">Free night delivery (fee INR 0) against the INR 25 fee. 42,000 customers, assigned at random on 28 September 2026. The whole test is analysed, so the dashboard filters do not apply here.</PageHeader>
      {results.data && novelty.data && <Conclusion r={results.data} n={novelty.data} />}
      <Await query={validation} className="h-28">
        {(v) => (
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Free-delivery users" value={num(v.sample_ratio.treatment)} sub={pct(100 * v.sample_ratio.treatment_share, 2)} />
            <Stat label="Control users" value={num(v.sample_ratio.control)} sub={pct(100 * (1 - v.sample_ratio.treatment_share), 2)} />
            <Stat label="Sample ratio" value={v.sample_ratio.mismatch_detected ? 'Mismatch' : 'As planned'} tone={v.sample_ratio.mismatch_detected ? 'bad' : 'good'} sub={`p = ${pValue(v.sample_ratio.p_value)}, alarm below 0.001`} />
            <Stat label="Validity checks" value={`${v.checks.filter((c) => c.passed).length} of ${v.checks.length} passed`} tone={v.valid ? 'good' : 'bad'} sub="See the diagnostics below" />
          </div>
        )}
      </Await>
      <Panel title="Effect of free delivery, with 95% intervals" hint="An interval that crosses the zero line is inconclusive and stays grey." footer="Relative change against control over eight weeks. Colours show proven changes only: green is higher, red is lower.">
        <Await query={results}>{(r) => <Intervals label="Lift by metric" rows={r.results.filter((e) => e.lift_pct !== null).map((e) => ({ label: e.metric, value: e.lift_pct!, low: e.lift_ci_pct![0], high: e.lift_ci_pct![1], tone: verdict(e).interval }))} />}</Await>
      </Panel>
      <Panel title="Main results" footer="p-values are Holm-adjusted over these six metrics. A result counts as significant only below 0.05 after adjustment."><Await query={results}>{(r) => <EffectTable rows={r.results} caption="Main results" adjusted />}</Await></Panel>
      <div className="grid gap-5 xl:grid-cols-2">
        <ChartPanel title="Orders per user by week" name="novelty" query={novelty} hint="Same assigned users in every week, so the groups stay comparable." rows={(d) => d.weeks}
          columns={[{ key: 'week_since_launch', label: 'Week' }, { key: 'treatment_orders_per_user', label: 'Free delivery', unit: 'orders' }, { key: 'control_orders_per_user', label: 'Control', unit: 'orders' }, { key: 'lift_pct', label: 'Lift', unit: 'pct' }, { key: 'p_value', label: 'p', align: 'right', render: (w) => pValue(w.p_value) }]}
          chart={(rows) => <Lines data={rows as never} x="week_since_launch" fromZero unit="orders" xFormat={(w) => `Week ${w}`} label="Night orders per assigned user by week and group"
            series={[{ key: 'treatment_orders_per_user', name: 'Free delivery', color: COLORS.free }, { key: 'control_orders_per_user', name: 'Control', color: COLORS.control }]} />} />
        <Panel title="Does the effect last?" hint="Lift in night orders per user, week by week. Coloured only when the week's own test gives p below 0.05." footer={novelty.data && `Weeks 1-4: ${pct(novelty.data.trend.lift_weeks_1_4_pct)}. Weeks 5-8: ${pct(novelty.data.trend.lift_weeks_5_8_pct)}. Change: ${signed(novelty.data.trend.change_in_lift_points, 1, ' points')} (${num(novelty.data.trend.change_in_lift_ci[0], 1)} to ${num(novelty.data.trend.change_in_lift_ci[1], 1)}).`}>
          <Await query={novelty}>{(d) => <Intervals label="Lift by week" rows={d.weeks.map((w) => ({ label: `Week ${w.week_since_launch}`, value: w.lift_pct, low: w.lift_ci_pct[0], high: w.lift_ci_pct[1], tone: weekTone(w) }))} />}</Await>
        </Panel>
        <Panel title="Randomisation diagnostics">
          <Await query={validation}>{(v) => (
            <ul className="space-y-2.5 text-sm">
              {v.checks.map((c) => <li key={c.check} className="flex gap-2.5">{c.passed ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-good" aria-label="Passed" /> : <XCircle className="mt-0.5 size-4 shrink-0 text-bad" aria-label="Failed" />}<span>{c.check}<span className="block text-xs text-muted">{c.detail}</span></span></li>)}
            </ul>
          )}</Await>
        </Panel>
        <Panel title="Were the groups alike before launch?" footer={validation.data?.balance_note}>
          <Await query={validation}>{(v) => <DataTable caption="Balance before launch" rows={v.balance} columns={[
            { key: 'characteristic', label: 'Before launch' }, { key: 'treatment', label: 'Free delivery', align: 'right', render: (b) => num(b.treatment, 2) }, { key: 'control', label: 'Control', align: 'right', render: (b) => num(b.control, 2) },
            { key: 'standardised_difference', label: 'Std. difference', align: 'right', render: (b) => num(b.standardised_difference, 3) },
          ]} />}</Await>
        </Panel>
      </div>
      <Panel title="Secondary metrics" footer="Not adjusted for multiple testing. Treat them as context."><Await query={results}>{(r) => <EffectTable rows={r.secondary} caption="Secondary results" />}</Await></Panel>
      <Panel title="How the effect was calculated">
        <Await query={results}>{(r) => (
          <div className="space-y-3 text-sm">
            <ol className="list-decimal space-y-1.5 pl-5">
              <li>Take every assigned user, also those who never ordered. Dropping them would compare self-selected groups.</li>
              <li>Add up night orders, revenue and margin per user since launch.</li>
              <li>Compare the group averages. Users were assigned at random, so the difference is caused by the offer.</li>
              <li>Get the 95% interval from {num(r.bootstrap_replicates)} bootstrap samples of whole users.</li>
              <li>Repeat the test with {num(r.permutation_replicates)} random re-assignments as a check without distribution assumptions.</li>
              <li>Repeat with pre-launch behaviour controlled, in case the groups differed by chance.</li>
            </ol>
            <DataTable caption="Methods by metric" rows={r.results} columns={[{ key: 'metric', label: 'Metric' }, { key: 'definition', label: 'Definition' }, { key: 'test', label: 'Test' }, { key: 'perm', label: 'Permutation p', align: 'right', render: (e) => pValue(e.p_value_permutation) }]} />
          </div>
        )}</Await>
      </Panel>
    </>
  )
}
