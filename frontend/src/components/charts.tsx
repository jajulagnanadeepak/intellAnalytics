import { type ReactNode, useRef } from 'react'
import {
  Area, Bar, BarChart, CartesianGrid, Cell, ComposedChart, LabelList, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { compact, day, full, num, tick, type Unit } from '@/lib/format'
import { cn } from '@/lib/utils'

export interface Series { key: string; name: string; color: string }
type Datum = Record<string, unknown>
export const COLORS = { night: 'var(--night)', day: 'var(--day)', free: 'var(--free)', control: 'var(--control)', neutral: 'var(--neutral)', pos: 'var(--pos)', neg: 'var(--neg)' }

const axis = { tick: { fill: 'var(--muted)', fontSize: 11 }, tickLine: false, axisLine: false } as const
const grid = <CartesianGrid vertical={false} stroke="var(--line)" />
const zero = <ReferenceLine y={0} stroke="var(--muted)" />

export const Legend = ({ series }: { series: Series[] }) => (
  <ul className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
    {series.map((s) => <li key={s.key} className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-sm" style={{ background: s.color }} />{s.name}</li>)}
  </ul>
)

function Tip({ active, payload, label, unit, format, note }: {
  active?: boolean; payload?: { name?: string; value?: unknown; color?: string; fill?: string; payload?: Datum }[]; label?: string | number; unit: Unit; format?: (v: string | number) => string; note?: (d: Datum) => ReactNode
}) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-lg border border-line bg-raised px-3 py-2 text-xs text-ink shadow-xl">
      <p className="mb-1 font-medium">{label !== undefined && format ? format(label) : label}</p>
      {payload.filter((p) => typeof p.value === 'number').map((p) => (
        <p key={p.name} className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-1.5 text-muted"><span aria-hidden className="size-2 rounded-sm" style={{ background: p.color ?? p.fill }} />{p.name}</span>
          <span className="tabular-nums">{full(p.value as number, unit)}</span>
        </p>
      ))}
      {note && payload[0]?.payload && <div className="mt-1 text-muted">{note(payload[0].payload)}</div>}
    </div>
  )
}

interface XYProps {
  data: Datum[]; x: string; series: Series[]; unit?: Unit; label: string; height?: number; xFormat?: (v: string | number) => string; onSelect?: (d: Datum) => void; note?: (d: Datum) => ReactNode
}
const Frame = ({ label, height = 260, children }: { label: string; height?: number; children: ReactNode }) => (
  <div role="img" aria-label={label} style={{ height }} className="w-full min-w-0">
    <ResponsiveContainer width="100%" height="100%" minWidth={0}>{children as never}</ResponsiveContainer>
  </div>
)
const pickDatum = (data: Datum[], onSelect?: (d: Datum) => void) => (state: { activeTooltipIndex?: number | string | null }) => {
  const d = state.activeTooltipIndex == null ? undefined : data[Number(state.activeTooltipIndex)]
  if (d) onSelect?.(d)
}

export function Lines({ data, x, series, unit = 'count', label, height, xFormat, onSelect, note, fromZero }: XYProps & { fromZero?: boolean }) {
  return (
    <>
      {series.length > 1 && <Legend series={series} />}
      <Frame label={label} height={height}>
        <LineChart data={data} margin={{ top: 8, right: 12, left: 0, bottom: 0 }} onClick={onSelect && pickDatum(data, onSelect)} className={onSelect && 'cursor-pointer'}>
          {grid}{zero}
          <XAxis dataKey={x} {...axis} tickFormatter={xFormat} minTickGap={16} />
          <YAxis {...axis} width={58} tickFormatter={(v: number) => tick(v, unit)} domain={fromZero ? [0, 'auto'] : ['auto', 'auto']} />
          <Tooltip content={<Tip unit={unit} format={xFormat} note={note} />} cursor={{ stroke: 'var(--muted)' }} />
          {series.map((s) => <Line key={s.key} dataKey={s.key} name={s.name} stroke={s.color} strokeWidth={2} dot={data.length <= 20 ? { r: 3, fill: s.color } : false} activeDot={{ r: 5 }} isAnimationActive={false} connectNulls />)}
        </LineChart>
      </Frame>
    </>
  )
}

/** Next round number that divides evenly into four axis steps. */
export function niceCeil(v: number): number {
  const unit = 10 ** Math.floor(Math.log10(v))
  return unit * ([1, 1.2, 1.6, 2, 2.4, 3, 4, 5, 6, 8, 10].find((m) => m * unit >= v * 0.9999) ?? 10)
}

export function Bars({ data, x, series, unit = 'count', label, height, xFormat, onSelect, note, stacked, horizontal, signColors, showValues }: XYProps & {
  stacked?: boolean; horizontal?: boolean; signColors?: boolean; showValues?: boolean
}) {
  // A tap has no hover before it, so the chart does not know the active bar yet: bars report taps themselves, and
  // the chart handler covers clicks beside a bar. The flag keeps one tap from counting twice.
  const handled = useRef(false)
  const onBar = onSelect && ((_: unknown, index: number) => {
    const d = data[index]
    if (!d) return
    handled.current = true
    onSelect(d)
  })
  const onChart = onSelect && ((state: Parameters<ReturnType<typeof pickDatum>>[0]) => {
    if (!handled.current) pickDatum(data, onSelect)(state)
    handled.current = false
  })
  const allNegative = data.every((d) => series.every((s) => Number(d[s.key] ?? 0) <= 0))
  const category = { dataKey: x, ...axis, tickFormatter: xFormat, interval: horizontal ? 0 : undefined, minTickGap: 8 } as const
  // Bars show size by length, so the axis must include zero. The library only does that by itself when some value is positive.
  const lowest = Math.min(...data.flatMap((d) => series.map((x) => Number(d[x.key] ?? 0))))
  const value = { ...axis, domain: allNegative && lowest < 0 ? [-niceCeil(-lowest * (showValues ? 1.12 : 1)), 0] as [number, number] : undefined, tickFormatter: (v: number) => tick(v, unit) } as const
  return (
    <>
      {series.length > 1 && <Legend series={series} />}
      <Frame label={label} height={height ?? (horizontal ? Math.max(140, data.length * 40 + 30) : undefined)}>
        <BarChart data={data} layout={horizontal ? 'vertical' : 'horizontal'} margin={{ top: 16, right: showValues && horizontal && !allNegative ? 64 : 12, left: 0, bottom: 0 }} barGap={2} barCategoryGap="22%"
          onClick={onChart} className={onSelect && 'cursor-pointer'}>
          <CartesianGrid vertical={!!horizontal} horizontal={!horizontal} stroke="var(--line)" />
          {horizontal ? <><XAxis type="number" {...value} /><YAxis type="category" {...category} width={96} /></> : <><XAxis {...category} /><YAxis {...value} width={58} /></>}
          {horizontal ? <ReferenceLine x={0} stroke="var(--muted)" /> : zero}
          <Tooltip content={<Tip unit={unit} format={xFormat} note={note} />} cursor={{ fill: 'var(--raised)', opacity: 0.6 }} />
          {series.map((s, i) => (
            <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} stackId={stacked ? 'all' : undefined} radius={stacked && i < series.length - 1 ? 0 : horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0]}
              maxBarSize={44} onClick={onBar} isAnimationActive={false} stroke={stacked ? 'var(--surface)' : undefined}>
              {signColors && data.map((d, j) => <Cell key={j} fill={d.observed ? COLORS.neutral : Number(d[s.key]) < 0 ? COLORS.neg : COLORS.pos} />)}
              {showValues && <LabelList dataKey={s.key} position={horizontal ? 'right' : 'top'} formatter={(v: unknown) => compact(v as number, unit)} fill="var(--ink)" fontSize={11} />}
            </Bar>
          ))}
        </BarChart>
      </Frame>
    </>
  )
}

export interface Step { label: string; value: number; kind: 'total' | 'step' }
/** Running totals for a waterfall. Totals start at zero, steps at the previous level. */
export function waterfallBars(steps: Step[]) {
  let level = 0
  return steps.map((s) => {
    const start = s.kind === 'total' ? 0 : level
    level = s.kind === 'total' ? s.value : level + s.value
    return { ...s, range: [Math.min(start, level), Math.max(start, level)] as [number, number], end: level }
  })
}
export function Waterfall({ steps, label, unit = 'inr' }: { steps: Step[]; label: string; unit?: Unit }) {
  const data = waterfallBars(steps)
  return (
    <div className="overflow-x-auto">
      <div className="min-w-[620px]">
        <Frame label={label} height={320}>
          <BarChart data={data} margin={{ top: 24, right: 8, left: 0, bottom: 4 }} barCategoryGap="18%">
            {grid}
            <XAxis dataKey="label" {...axis} interval={0} tick={{ fill: 'var(--muted)', fontSize: 10.5, width: 78 }} height={40} />
            <YAxis {...axis} width={62} tickFormatter={(v: number) => tick(v, unit)} />
            {zero}
            <Tooltip cursor={{ fill: 'var(--raised)', opacity: 0.6 }} content={({ active, payload }) => {
              const d = payload?.[0]?.payload as (typeof data)[number] | undefined
              return active && d ? <div className="rounded-lg border border-line bg-raised px-3 py-2 text-xs shadow-xl"><p className="font-medium">{d.label}</p><p className="tabular-nums">{full(d.value, unit)}</p></div> : null
            }} />
            <Bar dataKey="range" isAnimationActive={false} radius={3} maxBarSize={64}>
              {data.map((d) => <Cell key={d.label} fill={d.kind === 'total' ? COLORS.neutral : d.value < 0 ? COLORS.neg : COLORS.pos} />)}
              <LabelList dataKey="value" position="top" formatter={(v: unknown) => compact(v as number, unit)} fill="var(--ink)" fontSize={11} />
            </Bar>
          </BarChart>
        </Frame>
      </div>
    </div>
  )
}

/** Colour of a heatmap cell. Diverging around zero for signed values, one hue otherwise. */
export function cellColor(v: number | null, min: number, max: number, diverging: boolean): string {
  if (v === null) return 'transparent'
  const limit = diverging ? Math.max(Math.abs(min), Math.abs(max)) : max
  const share = limit ? Math.round(Math.min(1, Math.abs(diverging ? v : (v - Math.min(min, 0))) / limit) * 62) : 0
  return `color-mix(in oklab, var(${diverging && v < 0 ? '--neg' : '--pos'}) ${share}%, var(--mid))`
}
export function Heatmap({ rows, columns, values, unit, label, columnLabel = String, rowLabel = String, diverging, digits, onRow, onColumn, title }: {
  rows: (string | number)[]; columns: (string | number)[]; values: (number | null)[][]; unit: Unit; label: string; columnLabel?: (c: string | number) => string; rowLabel?: (r: string | number) => string
  diverging?: boolean; digits?: number; onRow?: (r: string | number) => void; onColumn?: (c: string | number) => void; title?: (r: number, c: number) => string
}) {
  const known = values.flat().filter((v): v is number => v !== null)
  const [min, max] = [Math.min(...known), Math.max(...known)]
  const Head = ({ children, onClick }: { children: ReactNode; onClick?: () => void }) =>
    onClick ? <button type="button" onClick={onClick} className="rounded px-1 text-muted underline decoration-dotted underline-offset-4 hover:text-ink">{children}</button> : <>{children}</>
  return (
    <div className="overflow-x-auto pb-1" tabIndex={0} role="region" aria-label={label}>
      <table className="w-full border-separate border-spacing-0.5 text-xs tabular-nums">
        <thead><tr><td />{columns.map((c) => <th key={c} scope="col" className="px-1 pb-1 font-medium text-muted"><Head onClick={onColumn && (() => onColumn(c))}>{columnLabel(c)}</Head></th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r}>
              <th scope="row" className="whitespace-nowrap pr-2 text-left font-medium text-muted"><Head onClick={onRow && (() => onRow(r))}>{rowLabel(r)}</Head></th>
              {columns.map((c, j) => {
                const v = values[i]?.[j] ?? null
                return <td key={c} title={title?.(i, j)} className={cn('h-8 min-w-11 rounded px-1 text-center', v === null && 'text-muted')} style={{ background: cellColor(v, min, max, !!diverging), color: v === null ? undefined : 'var(--cell-ink)' }}>
                  {v === null ? '–' : digits === undefined ? compact(v, unit).replace('₹', '') : num(v, digits)}
                </td>
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export interface IntervalRow { label: string; value: number; low: number; high: number; tone: 'good' | 'bad' | 'none' }
/** Point estimates with intervals around a zero line. Intervals that include zero stay grey. */
export function Intervals({ rows, label, suffix = '%' }: { rows: IntervalRow[]; label: string; suffix?: string }) {
  const low = Math.min(0, ...rows.map((r) => r.low)), high = Math.max(0, ...rows.map((r) => r.high))
  const pad = (high - low) * 0.06 || 1
  const at = (v: number) => `${(100 * (v - low + pad)) / (high - low + 2 * pad)}%`
  const color = { good: 'var(--good)', bad: 'var(--bad)', none: 'var(--neutral)' }
  return (
    <ul aria-label={label} className="space-y-3">
      {rows.map((r) => (
        <li key={r.label} className="grid items-center gap-x-4 gap-y-1 sm:grid-cols-[13rem_1fr_10.5rem]">
          <span className="text-sm">{r.label}</span>
          <span aria-hidden className="relative h-6 rounded bg-raised">
            <span className="absolute inset-y-0 w-px bg-muted" style={{ left: at(0) }} />
            <span className="absolute top-1/2 h-0.5 -translate-y-1/2" style={{ left: at(r.low), width: `calc(${at(r.high)} - ${at(r.low)})`, background: color[r.tone] }} />
            <span className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface" style={{ left: at(r.value), background: color[r.tone] }} />
          </span>
          <span className="text-xs tabular-nums text-muted">
            <b className="text-ink">{num(r.value, 1)}{suffix}</b> ({num(r.low, 1)} to {num(r.high, 1)})
          </span>
        </li>
      ))}
    </ul>
  )
}

export function ForecastChart({ data, label }: { data: { date: string; actual?: number; test?: number; forecast?: number; range?: [number, number] }[]; label: string }) {
  const series: Series[] = [
    { key: 'actual', name: 'Actual', color: COLORS.neutral }, { key: 'test', name: 'Test forecast (trained on the first 4 weeks)', color: COLORS.day }, { key: 'forecast', name: 'Forecast with 95% interval', color: COLORS.night },
  ]
  return (
    <>
      <Legend series={series} />
      <Frame label={label} height={320}>
        <ComposedChart data={data} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
          {grid}
          <XAxis dataKey="date" {...axis} tickFormatter={(d: string) => day(d)} minTickGap={28} />
          <YAxis {...axis} width={48} domain={[0, 'auto']} />
          <Tooltip content={<Tip unit="count" format={(d) => day(String(d), true)} />} cursor={{ stroke: 'var(--muted)' }} />
          <Area dataKey="range" name="95% interval" fill={COLORS.night} fillOpacity={0.18} stroke="none" isAnimationActive={false} />
          {series.map((s) => <Line key={s.key} dataKey={s.key} name={s.name} stroke={s.color} strokeWidth={2} dot={false} isAnimationActive={false} />)}
        </ComposedChart>
      </Frame>
    </>
  )
}
