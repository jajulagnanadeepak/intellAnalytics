import { create } from 'zustand'
import { persist } from 'zustand/middleware'

type Theme = 'dark' | 'light'
interface UiState {
  theme: Theme
  collapsed: boolean
  setTheme: (t: Theme) => void
  toggleSidebar: () => void
}

const applyTheme = (t: Theme) => document.documentElement.classList.toggle('dark', t === 'dark')

export const useUi = create<UiState>()(
  persist(
    (set) => ({
      theme: 'dark',
      collapsed: false,
      setTheme: (theme) => {
        applyTheme(theme)
        set({ theme })
      },
      toggleSidebar: () => set((s) => ({ collapsed: !s.collapsed })),
    }),
    { name: 'zippto-ui', onRehydrateStorage: () => (s) => s && applyTheme(s.theme) },
  ),
)
