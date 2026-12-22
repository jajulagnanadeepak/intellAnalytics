import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Component, lazy, type ReactNode } from 'react'
import { createBrowserRouter, Link, Navigate, Outlet, RouterProvider, useLocation } from 'react-router-dom'
import { Toaster } from 'sonner'
import { Shell } from './components/layout'
import { EmptyState, ErrorState, Loading } from './components/states'
import { Button, TipProvider } from './components/ui/primitives'
import { ApiError } from './lib/api'
import { NAV } from './lib/nav'
import { SessionProvider, useMe } from './lib/session'
import { ForgotPasswordPage, LoginPage, RegisterPage } from './pages/auth'
import { Landing, Privacy, Terms } from './pages/landing'
import { useUi } from './stores/ui'

export const createClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 5 * 60_000,
        refetchOnWindowFocus: false,
        // Repeat only what may fix itself: network trouble and server errors, not rejected requests.
        retry: (count, error) => count < 2 && (!(error instanceof ApiError) || error.status === 0 || error.status >= 500),
      },
    },
  })

/** A rendering error on one page must not take the navigation down with it. */
class PageBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null }
  static getDerivedStateFromError(error: Error) {
    return { error }
  }
  render() {
    return this.state.error ? <ErrorState error={new Error('This page could not be displayed. Reload to try again.')} onRetry={() => window.location.reload()} /> : this.props.children
  }
}

const page = (load: () => Promise<{ default: () => ReactNode }>) => {
  const P = lazy(load)
  return <PageBoundary><P /></PageBoundary>
}

/** The application needs a session; without one, sign in and come back to the same page. */
function Gate() {
  const me = useMe()
  const { pathname, search } = useLocation()
  if (me.isError) return <main className="grid min-h-dvh place-items-center"><ErrorState error={me.error} onRetry={() => void me.refetch()} /></main>
  if (me.data === undefined) return <main className="p-6"><Loading /></main>
  if (me.data === null) return <Navigate to={`/login?next=${encodeURIComponent(pathname + search)}`} replace />
  return <SessionProvider user={me.data}><Outlet /></SessionProvider>
}

const NotFound = () => <EmptyState title="This page does not exist" action={<Button asChild><Link to="/app">Go to the overview</Link></Button>} />

/** Addresses from before the application moved under /app keep working; anything else is a public 404. */
function Fallback() {
  const { pathname, search } = useLocation()
  if (NAV.some((n) => n.path === `/app${pathname}`)) return <Navigate to={`/app${pathname}${search}`} replace />
  return (
    <main className="grid min-h-dvh place-items-center p-6">
      <EmptyState title="This page does not exist" hint="Check the address, or start from the home page." action={<Button asChild variant="primary"><Link to="/">Go to the home page</Link></Button>} />
    </main>
  )
}

export const routes = [
  { path: '/', element: <Landing /> },
  { path: '/login', element: <LoginPage /> },
  { path: '/register', element: <RegisterPage /> },
  { path: '/forgot-password', element: <ForgotPasswordPage /> },
  { path: '/terms', element: <Terms /> },
  { path: '/privacy', element: <Privacy /> },
  {
    path: '/app',
    element: <Gate />,
    children: [
      {
        element: <Shell />,
        children: [
          { index: true, element: page(() => import('./pages/overview')) },
          { path: 'orders', element: page(() => import('./pages/orders')) },
          { path: 'night-vs-day', element: page(() => import('./pages/night-vs-day')) },
          { path: 'unit-economics', element: page(() => import('./pages/unit-economics')) },
          { path: 'cities', element: page(() => import('./pages/cities')) },
          { path: 'experiment', element: page(() => import('./pages/experiment')) },
          { path: 'customers', element: page(() => import('./pages/customers')) },
          { path: 'forecast', element: page(() => import('./pages/forecast')) },
          { path: 'scenarios', element: page(() => import('./pages/scenarios')) },
          { path: 'assistant', element: page(() => import('./pages/assistant')) },
          { path: 'reports', element: page(() => import('./pages/reports')) },
          { path: 'data-quality', element: page(() => import('./pages/data-quality')) },
          { path: 'sql', element: page(() => import('./pages/sql')) },
          { path: 'pipeline', element: page(() => import('./pages/pipeline')) },
          { path: 'settings', element: page(() => import('./pages/settings')) },
          { path: '*', element: <NotFound /> },
        ],
      },
    ],
  },
  { path: '*', element: <Fallback /> },
]

export function App({ client, router }: { client: QueryClient; router: ReturnType<typeof createBrowserRouter> }) {
  const theme = useUi((s) => s.theme)
  return (
    <QueryClientProvider client={client}>
      <TipProvider delayDuration={200}>
        <RouterProvider router={router} />
        <Toaster theme={theme} position="bottom-right" />
      </TipProvider>
    </QueryClientProvider>
  )
}
