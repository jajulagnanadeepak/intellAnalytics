import { Link } from 'react-router-dom'
import { num, signed } from '@/lib/format'
import { HOME } from '@/lib/nav'
import { useAnalysis } from '@/lib/queries'
import { ForecastChart } from './charts'
import { Panel } from './panel'
import { Await } from './states'

interface Series { city: string; last_28_days_actual: number; forecast_28_days: number; points: { date: string; forecast: number; low_95: number; high_95: number }[]; history: { date: string; actual: number }[]; holdout: { date: string; forecast: number }[] }
interface Forecast { model_label: string; series: Series[]; interval_method: string }

/** The next four weeks of night orders for all cities, from the same model as the Demand Forecasting page. */
export function ForecastSummary() {
  const q = useAnalysis<Forecast>('/analytics/forecast')
  const s = q.data?.series.find((x) => x.city === 'All cities') ?? q.data?.series[0]
  return (
    <Panel title="Night demand forecast" hint={q.data?.interval_method}
      action={s && <span className="text-xs text-muted tabular-nums">Next 28 days: <b className="font-semibold text-ink">{num(s.forecast_28_days)}</b> ({signed(100 * (s.forecast_28_days / s.last_28_days_actual - 1))} on the last 28)</span>}
      footer={<>Model: {q.data?.model_label ?? '…'}. Cities, weeks and model accuracy are in <Link className="text-brand underline" to={`${HOME}/forecast`}>Demand Forecasting</Link>.</>}>
      <Await query={q} empty={(f) => f.series.length === 0} className="h-80">
        {() => {
          const test = new Map(s!.holdout.map((h) => [h.date, h.forecast]))
          const data = [...s!.history.map((h) => ({ date: h.date, actual: h.actual, test: test.get(h.date) })), ...s!.points.map((p) => ({ date: p.date, forecast: p.forecast, range: [p.low_95, p.high_95] as [number, number] }))]
          return <ForecastChart data={data} label={`Actual and forecast night orders per day, ${s!.city}`} />
        }}
      </Await>
    </Panel>
  )
}
