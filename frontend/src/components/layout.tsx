import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarRange, ChevronRight, LogOut, Menu, Moon, PanelLeftClose, PanelLeftOpen, Settings, Sun } from 'lucide-react'
import { Suspense, useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { getData, send } from '@/lib/api'
import { day, moment } from '@/lib/format'
import { HOME, NAV } from '@/lib/nav'
import { forgetSession, useAccess, useUser } from '@/lib/session'
import type { Freshness } from '@/lib/types'
import { cn } from '@/lib/utils'
import { useFilters } from '@/stores/filters'
import { useUi } from '@/stores/ui'
import { Brand } from './brand'
import { FilterBar } from './filter-bar'
import { ErrorState, Loading } from './states'
import { Button, Dialog, Popover, Tip } from './ui/primitives'

export { Brand }

function Navigation({ collapsed, onNavigate }: { collapsed?: boolean; onNavigate?: () => void }) {
  const can = useAccess()
  const items = NAV.filter((n) => !n.areas.length || can(...n.areas))
  return (
    <nav aria-label="Main" className="space-y-5">
      {[...new Set(items.map((i) => i.section))].map((section) => (
        <div key={section}>
          <p className={cn('mb-1.5 px-3 text-[11px] font-medium text-muted', collapsed && 'sr-only')}>{section}</p>
          <ul className="space-y-0.5">
            {items.filter((i) => i.section === section).map(({ path, title, icon: Icon }) => {
              const link = (
                <NavLink to={path} end={path === HOME} onClick={onNavigate} aria-label={collapsed ? title : undefined}
                  className={({ isActive }) => cn('relative flex h-9 items-center gap-3 rounded-lg px-3 text-sm text-muted transition-colors hover:bg-raised hover:text-ink',
                    isActive && 'bg-brand/12 font-medium text-ink before:absolute before:inset-y-2 before:-left-3 before:w-[3px] before:rounded-r-full before:bg-brand [&>svg]:text-brand',
                    collapsed && 'justify-center px-0')}>
                  <Icon className="size-4 shrink-0" aria-hidden />{!collapsed && <span className="truncate">{title}</span>}
                </NavLink>
              )
              return <li key={path}>{collapsed ? <Tip text={title}>{link}</Tip> : link}</li>
            })}
          </ul>
        </div>
      ))}
    </nav>
  )
}

function FreshnessBadge() {
  const { data } = useQuery({ queryKey: ['freshness'], queryFn: () => getData<Freshness>('/freshness'), refetchInterval: 60_000 })
  if (!data) return null
  return (
    <Popover align="end" className="w-80 p-4 text-sm" trigger={<Button size="sm" variant="ghost" className="text-muted max-md:hidden"><CalendarRange aria-hidden />Data to {day(data.data_to, true)}</Button>}>
      <h2 className="font-semibold">Data freshness</h2>
      <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
        <dt className="text-muted">Orders cover</dt><dd>{day(data.data_from)} to {day(data.data_to, true)}</dd>
        <dt className="text-muted">Metrics built</dt><dd>{moment(data.metrics_built_at)}</dd>
      </dl>
      <h3 className="mt-3 text-xs font-medium text-muted">Source files, last checked</h3>
      <ul className="mt-1 space-y-1 text-xs">
        {data.datasets.map((d) => <li key={d.dataset} className="flex justify-between gap-3"><span>{d.dataset}</span><span className="text-muted">{moment(d.checked_at)}</span></li>)}
      </ul>
    </Popover>
  )
}

const initialsOf = (name: string) => name.split(/\s+/).filter(Boolean).map((w) => w[0]).slice(0, 2).join('').toUpperCase()
const Avatar = ({ name, className }: { name: string; className?: string }) => (
  <span aria-hidden className={cn('grid size-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-brand/30 to-accent/25 text-xs font-semibold text-ink', className)}>{initialsOf(name)}</span>
)

function useSignOut() {
  const client = useQueryClient()
  const navigate = useNavigate()
  const reset = useFilters((s) => s.reset)
  return async () => {
    await send('POST', '/auth/logout').catch(() => undefined)
    reset()
    forgetSession(client)
    navigate('/login', { replace: true, state: { notice: 'You have signed out.' } })
  }
}

function UserMenu() {
  const user = useUser()
  const signOut = useSignOut()
  return (
    <Popover align="end" trigger={<button type="button" aria-label="Account" className="rounded-full"><Avatar name={user.full_name} /></button>}>
      <div className="flex items-center gap-3 px-2 pb-3 pt-1">
        <Avatar name={user.full_name} />
        <div className="min-w-0"><p className="truncate text-sm font-medium">{user.full_name}</p><p className="truncate text-xs text-muted">{user.email}</p><p className="text-xs text-muted">{user.role_label}</p></div>
      </div>
      <div className="border-t border-line pt-1.5">
        <Button asChild variant="ghost" className="w-full justify-start"><Link to={`${HOME}/settings`}><Settings />Settings</Link></Button>
        <Button variant="ghost" className="w-full justify-start" onClick={() => void signOut()}><LogOut />Sign out</Button>
      </div>
    </Popover>
  )
}

function SidebarProfile({ collapsed }: { collapsed: boolean }) {
  const user = useUser()
  const signOut = useSignOut()
  const out = <Button variant="ghost" size="icon" className="text-muted" aria-label="Sign out" onClick={() => void signOut()}><LogOut /></Button>
  if (collapsed) return <div className="flex flex-col items-center gap-1"><Tip text={`${user.full_name}, ${user.role_label}`}><span><Avatar name={user.full_name} /></span></Tip><Tip text="Sign out">{out}</Tip></div>
  return (
    <div className="flex items-center gap-2.5 rounded-lg px-1.5">
      <Avatar name={user.full_name} />
      <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{user.full_name}</p><p className="truncate text-xs text-muted">{user.role_label}</p></div>
      <Tip text="Sign out">{out}</Tip>
    </div>
  )
}

export function Shell() {
  const { theme, setTheme, collapsed, toggleSidebar } = useUi()
  const [drawer, setDrawer] = useState(false)
  const { pathname } = useLocation()
  const can = useAccess()
  const page = NAV.find((n) => n.path === pathname.replace(/\/$/, ''))
  const allowed = !page?.areas.length || can(...page.areas)
  useEffect(() => {
    document.title = page ? `${page.title} · Zippto Intelligence` : 'Zippto Intelligence'
    window.scrollTo(0, 0)
  }, [page])
  return (
    <div className="flex min-h-dvh">
      <a href="#main" className="sr-only z-50 rounded-lg bg-brand px-3 py-2 text-brand-ink focus:not-sr-only focus:fixed focus:left-3 focus:top-3">Skip to content</a>
      <aside className={cn('sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-line bg-surface transition-[width] lg:flex', collapsed ? 'w-17' : 'w-64')}>
        <div className={cn('flex h-16 items-center px-5', collapsed && 'justify-center px-0')}><Link to={HOME} aria-label="Zippto Intelligence, overview"><Brand small={collapsed} /></Link></div>
        <div className="flex-1 overflow-y-auto px-3 py-3"><Navigation collapsed={collapsed} /></div>
        <div className="space-y-2 border-t border-line p-3">
          <SidebarProfile collapsed={collapsed} />
          <Button variant="ghost" size="sm" className={cn('w-full text-muted', !collapsed && 'justify-start px-3')} onClick={toggleSidebar} aria-label={collapsed ? 'Expand navigation' : undefined}>
            {collapsed ? <PanelLeftOpen /> : <><PanelLeftClose />Collapse</>}
          </Button>
        </div>
      </aside>
      <Dialog side="left" open={drawer} onOpenChange={setDrawer} title="Zippto Intelligence">
        <div className="flex h-full flex-col gap-4"><div className="flex-1"><Navigation onNavigate={() => setDrawer(false)} /></div><div className="border-t border-line pt-3"><SidebarProfile collapsed={false} /></div></div>
      </Dialog>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 border-b border-line bg-bg/85 backdrop-blur">
          <div className="flex h-16 items-center gap-2 px-4 sm:px-6">
            <Button variant="ghost" size="icon" className="-ml-2 lg:hidden" onClick={() => setDrawer(true)} aria-label="Open navigation"><Menu /></Button>
            <nav aria-label="Breadcrumb" className="min-w-0 flex-1">
              <ol className="flex items-center gap-1.5 text-sm">
                <li className="text-muted max-sm:hidden">{page && page.path !== HOME ? <Link to={HOME} className="hover:text-ink">Overview</Link> : 'Zippto'}</li>
                {page && page.path !== HOME && <><ChevronRight className="size-3.5 text-muted max-sm:hidden" aria-hidden /><li className="text-muted max-md:hidden">{page.section}</li><ChevronRight className="size-3.5 text-muted max-md:hidden" aria-hidden /></>}
                {page && page.path === HOME && <ChevronRight className="size-3.5 text-muted max-sm:hidden" aria-hidden />}
                {page && <li className="truncate font-medium" aria-current="page">{page.title}</li>}
              </ol>
            </nav>
            <FreshnessBadge />
            <Tip text={theme === 'dark' ? 'Light theme' : 'Dark theme'}>
              <Button variant="ghost" size="icon" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} aria-label={theme === 'dark' ? 'Use light theme' : 'Use dark theme'}>{theme === 'dark' ? <Sun /> : <Moon />}</Button>
            </Tip>
            <UserMenu />
          </div>
          {page?.filters && allowed && <FilterBar />}
        </header>
        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[1500px] flex-1 space-y-6 p-4 focus:outline-none sm:p-6 lg:p-8">
          {allowed ? <Suspense fallback={<Loading />}><Outlet /></Suspense> : <ErrorState error={new Error('Your role does not include this page.')} />}
        </main>
      </div>
    </div>
  )
}
