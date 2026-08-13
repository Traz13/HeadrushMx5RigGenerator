import { create } from 'zustand'
import type { AppSettings } from '../../../preload/types'

interface SettingsState {
  settings: AppSettings | null
  loading: boolean
  load: () => Promise<void>
  update: (partial: Partial<AppSettings>) => Promise<void>
}

export const useSettingsStore = create<SettingsState>((set) => ({
  settings: null,
  loading: false,

  load: async () => {
    set({ loading: true })
    const settings = await window.rigApi.getSettings()
    set({ settings, loading: false })
  },

  update: async (partial) => {
    const settings = await window.rigApi.setSettings(partial)
    set({ settings })
  }
}))
