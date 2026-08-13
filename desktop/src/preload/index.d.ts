import { ElectronAPI } from '@electron-toolkit/preload'
import type { RigApi } from './types'

declare global {
  interface Window {
    electron: ElectronAPI
    rigApi: RigApi
  }
}
