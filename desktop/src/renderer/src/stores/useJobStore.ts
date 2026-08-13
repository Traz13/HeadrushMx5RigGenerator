import { create } from 'zustand'
import type { RigDoneResult } from '../../../preload/types'

export type JobStatus = 'idle' | 'running' | 'done' | 'error'

interface JobState {
  jobId: string | null
  status: JobStatus
  lines: string[]
  result: RigDoneResult | null
  error: { message: string; type: string } | null
  startJob: (jobId: string) => void
  addLine: (jobId: string, line: string) => void
  finish: (jobId: string, result: RigDoneResult) => void
  fail: (jobId: string, message: string, type: string) => void
  reset: () => void
}

export const useJobStore = create<JobState>((set, get) => ({
  jobId: null,
  status: 'idle',
  lines: [],
  result: null,
  error: null,

  startJob: (jobId) => set({ jobId, status: 'running', lines: [], result: null, error: null }),

  addLine: (jobId, line) => {
    if (get().jobId !== jobId) return
    set((state) => ({ lines: [...state.lines, line] }))
  },

  finish: (jobId, result) => {
    if (get().jobId !== jobId) return
    set({ status: 'done', result })
  },

  fail: (jobId, message, type) => {
    if (get().jobId !== jobId) return
    set({ status: 'error', error: { message, type } })
  },

  reset: () => set({ jobId: null, status: 'idle', lines: [], result: null, error: null })
}))
