import { useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { toast } from 'sonner'
import { PageHeader, Panel } from '@/components/panel'
import { Await } from '@/components/states'
import { DataTable } from '@/components/table'
import { Badge, Button, Field, Input, Segmented, Select } from '@/components/ui/primitives'
import { get, send } from '@/lib/api'
import { moment } from '@/lib/format'
import { useAnalysis } from '@/lib/queries'
import { useAccess, useUser } from '@/lib/session'
import type { GlossaryEntry, User } from '@/lib/types'
import { useUi } from '@/stores/ui'

const ROLES = { cfo: 'CFO', growth_manager: 'Growth Manager', operations_manager: 'Operations Manager', data_analyst: 'Data Analyst', admin: 'Administrator', viewer: 'Viewer (overview only)' }
const AREA: Record<string, string> = { overview: 'Orders and cities', finance: 'Margins and scenarios', experiment: 'Experiment', customers: 'Customers', forecast: 'Forecast', data: 'SQL, data quality and pipeline', reports: 'Reports', assistant: 'Assistant', admin: 'Accounts' }

function Password() {
  const [error, setError] = useState('')
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const form = e.currentTarget
    const f = new FormData(form)
    if (f.get('new') !== f.get('repeat')) return setError('The new passwords do not match.')
    try {
      await send('POST', '/auth/password', { current_password: f.get('current'), new_password: f.get('new') })
      setError('')
      form.reset()
      toast.success('Password changed. Other sessions were signed out.')
    } catch (err) {
      setError((err as Error).message)
    }
  }
  return (
    <Panel title="Change password">
      <form onSubmit={(e) => void submit(e)} className="space-y-3">
        <Field label="Current password"><Input name="current" type="password" autoComplete="current-password" required /></Field>
        <Field label="New password" hint="At least 12 characters"><Input name="new" type="password" autoComplete="new-password" minLength={12} required /></Field>
        <Field label="Repeat the new password"><Input name="repeat" type="password" autoComplete="new-password" minLength={12} required /></Field>
        {error && <p role="alert" className="text-sm text-bad">{error}</p>}
        <Button type="submit" variant="primary">Change password</Button>
      </form>
    </Panel>
  )
}

function Accounts() {
  const me = useUser()
  const client = useQueryClient()
  const q = useQuery({ queryKey: ['users'], queryFn: () => get<User[]>('/users') })
  const act = (work: Promise<unknown>, done: string) => work.then(() => { void client.invalidateQueries({ queryKey: ['users'] }); toast.success(done); return true }, (e: Error) => { toast.error(e.message); return false })
  const add = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const form = e.currentTarget
    if (await act(send('POST', '/users', Object.fromEntries(new FormData(form))), 'Account created')) form.reset()
  }
  return (
    <Panel title="Accounts" className="lg:col-span-2">
      <Await query={q}>
        {(users) => <DataTable caption="Accounts" rows={users} columns={[
          { key: 'full_name', label: 'Name' }, { key: 'email', label: 'Email' },
          { key: 'role', label: 'Role', render: (u) => <Select aria-label={`Role of ${u.full_name}`} className="h-8 w-auto text-xs" disabled={u.id === me.id} value={u.role} onChange={(e) => void act(send('PATCH', `/users/${u.id}`, { role: e.target.value }), 'Role changed')}>{Object.entries(ROLES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select> },
          { key: 'last_login_at', label: 'Last sign-in', render: (u) => (u.last_login_at ? moment(u.last_login_at) : 'never') },
          { key: 'is_active', label: 'Access', render: (u) => <Button size="sm" disabled={u.id === me.id} variant={u.is_active ? 'danger' : 'outline'} onClick={() => void act(send('PATCH', `/users/${u.id}`, { is_active: !u.is_active }), u.is_active ? 'Access removed' : 'Access restored')}>{u.is_active ? 'Deactivate' : 'Activate'}</Button> },
        ]} />}
      </Await>
      <form onSubmit={(e) => void add(e)} className="mt-5 grid items-end gap-3 border-t border-line pt-4 sm:grid-cols-2 xl:grid-cols-5">
        <Field label="Name"><Input name="full_name" required maxLength={120} /></Field><Field label="Email"><Input name="email" type="email" required /></Field>
        <Field label="Role"><Select name="role" defaultValue="data_analyst">{Object.entries(ROLES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        <Field label="Initial password"><Input name="password" type="password" minLength={12} required autoComplete="new-password" /></Field><Button type="submit" variant="primary">Create account</Button>
      </form>
    </Panel>
  )
}

export default function Settings() {
  const user = useUser()
  const can = useAccess()
  const { theme, setTheme } = useUi()
  const glossary = useAnalysis<GlossaryEntry[]>('/glossary')
  return (
    <>
      <PageHeader title="Settings" />
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Profile and display">
          <dl className="grid grid-cols-[7rem_1fr] gap-y-2.5 text-sm"><dt className="text-muted">Name</dt><dd>{user.full_name}</dd><dt className="text-muted">Email</dt><dd className="break-all">{user.email}</dd><dt className="text-muted">Role</dt><dd>{user.role_label}</dd>
            <dt className="text-muted">Access to</dt><dd className="flex flex-wrap gap-1">{user.areas.map((a) => <Badge key={a}>{AREA[a] ?? a}</Badge>)}</dd></dl>
          <div className="mt-5 space-y-1.5"><p className="text-xs font-medium text-muted">Theme</p><Segmented label="Theme" value={theme} onChange={setTheme} options={[{ value: 'dark', label: 'Dark' }, { value: 'light', label: 'Light' }]} /></div>
        </Panel>
        <Password />
        {can('admin') && <Accounts />}
        <Panel title="Metric glossary" className="lg:col-span-2">
          <Await query={glossary}>{(g) => <DataTable caption="Metric glossary" rows={g} columns={[{ key: 'name', label: 'Metric', render: (m) => <span className="font-medium">{m.name}</span> }, { key: 'definition', label: 'Definition', render: (m) => <span className="block min-w-64">{m.definition}</span> }, { key: 'formula', label: 'Formula', render: (m) => <span className="block min-w-48">{m.formula}</span> }, { key: 'source', label: 'Source', render: (m) => <code className="font-mono text-[11px] text-muted">{m.source}</code> }]} />}</Await>
        </Panel>
      </div>
    </>
  )
}
