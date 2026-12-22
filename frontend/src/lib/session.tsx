import { type QueryClient, useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, type ReactNode, useContext, useEffect } from 'react'
import { ApiError, get } from './api'
import type { Area, User } from './types'

const Session = createContext<User | null>(null)
/** Set when the server ends a session, so the sign-in page can say why it appeared. */
export const EXPIRED_KEY = 'zippto:session-expired'

/** Show the sign-in page and drop everything the last user loaded. 'me' is changed in place: removing it would leave its observers with the old user. */
export function forgetSession(client: QueryClient) {
  client.setQueryData(['me'], null)
  client.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' })
}

export function useMe() {
  return useQuery({
    queryKey: ['me'],
    queryFn: () => get<User>('/auth/me').catch((e) => (e instanceof ApiError && e.status === 401 ? null : Promise.reject(e))),
    staleTime: 5 * 60_000,
  })
}

export function SessionProvider({ user, children }: { user: User; children: ReactNode }) {
  const client = useQueryClient()
  useEffect(() => {
    const signedOut = () => {
      sessionStorage.setItem(EXPIRED_KEY, '1')
      forgetSession(client)
    }
    window.addEventListener('zippto:signed-out', signedOut)
    return () => window.removeEventListener('zippto:signed-out', signedOut)
  }, [client])
  return <Session.Provider value={user}>{children}</Session.Provider>
}

export function useUser(): User {
  const user = useContext(Session)
  if (!user) throw new Error('useUser needs a signed-in user')
  return user
}

export const useAccess = () => {
  const { areas } = useUser()
  return (...needed: Area[]) => needed.some((a) => areas.includes(a))
}
