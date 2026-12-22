/** Number and date formatting. One place, so a value looks the same in every chart, card and table. */
export type Unit = 'count' | 'inr' | 'pct' | 'minutes' | 'orders'
type Value = number | null | undefined

const DASH = '–'
const plain = (digits: number) => new Intl.NumberFormat('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })

export function num(v: Value, digits = 0): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return DASH
  const text = plain(digits).format(v)
  return /^-0(\.0+)?$/.test(text) ? text.slice(1) : text
}

export function inr(v: Value, digits = 0): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return DASH
  const text = num(Math.abs(v), digits)
  return `${v < 0 && Number(text.replaceAll(',', '')) !== 0 ? '-' : ''}₹${text}`
}

/** Short form for cards and axes: 12.3K, 4.56M. */
export function compact(v: Value, unit: Unit = 'count'): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return DASH
  if (unit === 'pct') return pct(v)
  if (unit === 'minutes') return `${num(v, 1)} min`
  const a = Math.abs(v)
  const [scaled, suffix] = a >= 1e6 ? [a / 1e6, 'M'] : a >= 1e4 ? [a / 1e3, 'K'] : [a, '']
  const digits = suffix ? (scaled >= 100 ? 1 : 2) : unit === 'inr' && a < 1000 ? 2 : 0
  return `${v < 0 ? '-' : ''}${unit === 'inr' ? '₹' : ''}${num(scaled, digits)}${suffix}`
}

/** Axis ticks: as few digits as the value needs. */
export function tick(v: number, unit: Unit = 'count'): string {
  const a = Math.abs(v)
  const [scaled, suffix] = a >= 1e6 ? [a / 1e6, 'M'] : a >= 1e3 ? [a / 1e3, 'K'] : [a, '']
  const text = `${Number(scaled.toPrecision(3))}${suffix}`
  return `${v < 0 ? '-' : ''}${unit === 'inr' ? '₹' : ''}${text}${unit === 'pct' ? '%' : ''}`
}

export const pct = (v: Value, digits = 1) => (num(v, digits) === DASH ? DASH : `${num(v, digits)}%`)

export function signed(v: Value, digits = 1, suffix = '%'): string {
  const text = num(v, digits)
  return text === DASH ? DASH : `${v! > 0 && Number(text.replaceAll(',', '')) !== 0 ? '+' : ''}${text}${suffix}`
}

export function full(v: Value, unit: Unit): string {
  if (unit === 'pct') return pct(v, 2)
  if (unit === 'inr') return inr(v, 2)
  if (unit === 'minutes') return v == null ? DASH : `${num(v, 1)} min`
  return num(v, unit === 'orders' ? 4 : 0)
}

export const pValue = (p: Value) => (p == null ? DASH : p < 0.0001 ? '< 0.0001' : num(p, 4))

/** Calendar dates have no time zone; read them as written. */
export function day(iso: string | null | undefined, withYear = false): string {
  if (!iso) return DASH
  return new Date(`${iso.slice(0, 10)}T00:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC', ...(withYear ? { year: 'numeric' } : {}) })
}

/** Moments are shown in India time, whatever the viewer's own zone is. */
export function moment(iso: string | null | undefined): string {
  if (!iso) return DASH
  return `${new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' })} IST`
}

export const hourLabel = (h: number) => `${String(h).padStart(2, '0')}:00`
export const titleCase = (s: string) => s.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase())
export const GROUP_LABEL: Record<string, string> = { free_delivery: 'Free delivery', control: 'Control' }
