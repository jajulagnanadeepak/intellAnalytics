import { useState } from 'react'
import { ForecastChart } from '@/components/charts'
import { PageHeader, Panel, Stat } from '@/components/panel'
import { Await } from '@/components/states'
import { CsvButton, DataTable } from '@/components/table'
import { Badge, Select } from '@/components/ui/primitives'
import { day, num, pct, signed } from '@/lib/format'
import { useAnalysis } from '@/lib/queries'

interface Series {
  city: string; last_28_days_actual: number; forecast_28_days: number; daily_interval_coverage_check_pct: number
  points: { date: string; forecast: number; low_95: number; high_95: number }[]; history: { date: string; actual: number }[]; holdout: { date: string; actual: number; forecast: number }[]
  weekly: { week_ahead: number; start: string; forecast: number }[]
}
interface Forecast { model: string; model_label: string; series: Series[]; interval_method: string; assumptions: string[] }
interface Accuracy { mae: number; rmse: number; wape_pct: number; bias_pct: number }
interface Evaluation { selected_model: string; selection_rule: string; caveat: string; noise_floor: { poisson_mae: number; note: string }; models: { model: string; label: string; is_baseline: boolean; holdout: Accuracy; rolling_origin: Accuracy; wape_improvement_vs_baseline_pct: number }[] }

export default function ForecastPage() {
  const [model, setModel] = useState('')
  const [city, setCity] = useState('All cities')
  const evaluation = useAnalysis<Evaluation>('/analytics/forecast/evaluation')
  const q = useAnalysis<Forecast>('/analytics/forecast', { model: model || null })
  return (
    <>
      <PageHeader title="Demand Forecasting" action={<>
        <Select aria-label="City" className="w-auto" value={city} onChange={(e) => setCity(e.target.value)}>{(q.data?.series ?? [{ city }]).map((s) => <option key={s.city}>{s.city}</option>)}</Select>
        <Select aria-label="Model" className="w-auto max-w-64" value={model} onChange={(e) => setModel(e.target.value)}><option value="">Best model</option>{evaluation.data?.models.map((m) => <option key={m.model} value={m.model}>{m.label}</option>)}</Select>
      </>}>Delivered night orders for the next four weeks. The model is chosen by its error on later days it had not seen.</PageHeader>
      <Await query={q} className="h-96">
        {(f) => {
          const s = f.series.find((x) => x.city === city) ?? f.series[0]!
          const test = new Map(s.holdout.map((h) => [h.date, h.forecast]))
          const data = [...s.history.map((h) => ({ date: h.date, actual: h.actual, test: test.get(h.date) })), ...s.points.map((p) => ({ date: p.date, forecast: p.forecast, range: [p.low_95, p.high_95] as [number, number] }))]
          return (
            <div className="space-y-5">
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Stat label="Next 28 days" value={num(s.forecast_28_days)} sub={`${num(s.forecast_28_days / 28)} orders per day`} />
                <Stat label="Last 28 days" value={num(s.last_28_days_actual)} sub={`${signed(100 * (s.forecast_28_days / s.last_28_days_actual - 1))} expected change`} />
                <Stat label="Single-day range" value={`${num(s.points[0]!.low_95)} to ${num(s.points[0]!.high_95)}`} sub="95% interval, first day" />
                <Stat label="Interval check" value={pct(s.daily_interval_coverage_check_pct, 0)} sub="of past test days fell inside a 95% interval" />
              </div>
              <Panel title={`Night orders per day, ${s.city}`} hint={f.interval_method} footer={`Model: ${f.model_label}. The orange line shows what the model would have forecast from the first four weeks alone.`} action={<CsvButton name="forecast" columns={['date', 'forecast', 'low_95', 'high_95']} rows={s.points} />}>
                <ForecastChart data={data} label={`Actual, test forecast and forecast of night orders for ${s.city}`} />
              </Panel>
              <div className="grid gap-5 xl:grid-cols-2">
                <Panel title="By week"><DataTable caption="Forecast by week" rows={s.weekly} columns={[{ key: 'week_ahead', label: 'Week ahead' }, { key: 'start', label: 'Starts', render: (w) => day(w.start, true) }, { key: 'forecast', label: 'Night orders', unit: 'count' }]} /></Panel>
                <Panel title="By city"><DataTable caption="Forecast by city" rows={f.series} onRow={(r) => setCity(r.city)} rowLabel={(r) => `Show ${r.city}`} columns={[{ key: 'city', label: 'City' }, { key: 'last_28_days_actual', label: 'Last 28 days', unit: 'count' }, { key: 'forecast_28_days', label: 'Next 28 days', unit: 'count' }]} /></Panel>
              </div>
              <Panel title="Assumptions"><ul className="list-disc space-y-1 pl-5 text-sm">{f.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></Panel>
            </div>
          )
        }}
      </Await>
      <Panel title="How accurate are the models?" footer={evaluation.data?.caveat} hint="WAPE is the sum of errors as a share of all orders. Lower is better.">
        <Await query={evaluation}>
          {(e) => <>
            <DataTable caption="Model accuracy" rows={e.models} columns={[
              { key: 'label', label: 'Model', render: (m) => <span className="flex flex-wrap items-center gap-2">{m.label}{m.model === e.selected_model && <Badge tone="good">chosen</Badge>}{m.is_baseline && <Badge>baseline</Badge>}</span> },
              { key: 'mae', label: 'MAE', align: 'right', render: (m) => num(m.rolling_origin.mae, 1) }, { key: 'rmse', label: 'RMSE', align: 'right', render: (m) => num(m.rolling_origin.rmse, 1) }, { key: 'wape', label: 'WAPE', align: 'right', render: (m) => pct(m.rolling_origin.wape_pct, 2) },
              { key: 'gain', label: 'Against baseline', align: 'right', render: (m) => (m.is_baseline ? '–' : signed(m.wape_improvement_vs_baseline_pct, 0)) }, { key: 'hold', label: 'WAPE, 4-week test', align: 'right', render: (m) => pct(m.holdout.wape_pct, 2) },
            ]} />
            <p className="mt-3 text-sm text-muted">Chance alone gives a daily error of about {num(e.noise_floor.poisson_mae)} orders, so there is little left to improve.</p>
          </>}
        </Await>
      </Panel>
    </>
  )
}
