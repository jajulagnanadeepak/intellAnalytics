/** All calls to the backend go through here. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message)
  }
}

const BASE = '/api/v1'
export type Params = Record<string, string | number | boolean | null | undefined | readonly (string | number)[]>

export function query(params: Params = {}): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === null || v === undefined || v === '') continue
    if (Array.isArray(v)) v.forEach((x) => q.append(k, String(x)))
    else q.append(k, String(v))
  }
  const s = q.toString()
  return s ? `?${s}` : ''
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  let response: Response
  try {
    response = await fetch(BASE + path, {
      credentials: 'same-origin',
      ...init,
      headers: { 'X-Requested-With': 'zippto-web', ...(init.body ? { 'Content-Type': 'application/json' } : {}), ...init.headers },
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e
    throw new ApiError(0, 'network', 'The server cannot be reached. Check your connection and try again.')
  }
  if (response.ok) return response
  const body = await response.json().catch(() => null)
  const validation = Array.isArray(body?.detail) ? body.detail.map((d: { loc?: string[]; msg?: string }) => `${d.loc?.at(-1) ?? ''}: ${d.msg ?? ''}`).join('. ') : undefined
  const error = new ApiError(response.status, body?.error?.code ?? 'error', body?.error?.message ?? validation ?? `The server answered with status ${response.status}.`, body?.error?.details)
  // A lost session must bring back the sign-in page, wherever it is noticed.
  if (error.status === 401 && !['/auth/me', '/auth/login', '/auth/password'].includes(path)) window.dispatchEvent(new Event('zippto:signed-out'))
  throw error
}

export const get = async <T>(path: string, params?: Params, signal?: AbortSignal): Promise<T> => (await request(path + query(params), { signal })).json()
/** Analytics endpoints wrap their result as {analysis, data}. */
export const getData = async <T>(path: string, params?: Params, signal?: AbortSignal): Promise<T> => (await get<{ data: T }>(path, params, signal)).data
export async function send<T>(method: 'POST' | 'PATCH' | 'DELETE', path: string, body?: unknown): Promise<T> {
  const r = await request(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })
  return r.status === 204 ? (undefined as T) : r.json()
}

export function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export async function download(path: string, params?: Params) {
  const r = await request(path + query(params))
  const name = /filename="([^"]+)"/.exec(r.headers.get('content-disposition') ?? '')?.[1] ?? 'zippto-export'
  saveBlob(await r.blob(), name)
  return { truncatedTo: r.headers.get('x-truncated-to') }
}

/** CSV of rows already on screen. Text that a spreadsheet would run as a formula gets a leading quote. */
export function toCsv(columns: string[], rows: Record<string, unknown>[]): string {
  const cell = (v: unknown) => {
    if (v === null || v === undefined) return ''
    let s = typeof v === 'object' ? JSON.stringify(v) : String(v)
    if (typeof v === 'string' && /^[=+\-@\t\r]/.test(s) && Number.isNaN(Number(s))) s = `'${s}`
    return /[",\n\r]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s
  }
  return '\uFEFF' + [columns.map(cell).join(','), ...rows.map((r) => columns.map((c) => cell(r[c])).join(','))].join('\r\n')
}
export const saveCsv = (name: string, columns: string[], rows: Record<string, unknown>[]) => saveBlob(new Blob([toCsv(columns, rows)], { type: 'text/csv;charset=utf-8' }), `${name}.csv`)
