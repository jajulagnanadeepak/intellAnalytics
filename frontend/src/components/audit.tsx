import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { get } from '@/lib/api'
import { moment, num, titleCase } from '@/lib/format'
import type { AuditEvent } from '@/lib/types'
import { Panel } from './panel'
import { Await } from './states'
import { DataTable } from './table'
import { Badge, Select } from './ui/primitives'

const ACTIONS = ['sql', 'assistant', 'scenario', 'report', 'export', 'pipeline_run', 'login', 'user_create', 'user_update', 'password_change', 'schedule_create', 'scheduled_report']
export function AuditPanel() {
  const [action, setAction] = useState('')
  const q = useQuery({ queryKey: ['audit', action], queryFn: () => get<AuditEvent[]>('/audit', { action, limit: 50 }), staleTime: 0 })
  return (
    <Panel title="Audit log" hint="Sign-ins, queries, assistant questions, scenarios, reports and pipeline runs." action={<Select aria-label="Action" className="h-8 w-auto text-xs" value={action} onChange={(e) => setAction(e.target.value)}><option value="">All actions</option>{ACTIONS.map((a) => <option key={a} value={a}>{titleCase(a)}</option>)}</Select>}>
      <Await query={q}>
        {(rows) => rows.length === 0 ? <p className="py-4 text-sm text-muted">Nothing logged yet.</p> : (
          <DataTable className="max-h-96" caption="Audit log" rows={rows} columns={[
            { key: 'created_at', label: 'Time', render: (e) => <span className="whitespace-nowrap">{moment(e.created_at)}</span> }, { key: 'user_email', label: 'User' }, { key: 'action', label: 'Action', render: (e) => titleCase(e.action) },
            { key: 'status', label: 'Result', render: (e) => <Badge tone={e.status === 'ok' ? 'good' : 'bad'}>{e.status}</Badge> }, { key: 'duration_ms', label: 'ms', align: 'right', render: (e) => num(e.duration_ms) },
            { key: 'detail', label: 'Detail', render: (e) => <code className="line-clamp-2 max-w-xl break-all font-mono text-[11px] text-muted" title={JSON.stringify(e.detail)}>{Object.keys(e.detail).length ? JSON.stringify(e.detail) : ''}</code> },
          ]} />
        )}
      </Await>
    </Panel>
  )
}
