import { contextBridge, ipcRenderer } from 'electron'
import { electronAPI } from '@electron-toolkit/preload'
import type {
  RigApi,
  RigProgressPayload,
  RigDonePayload,
  RigErrorPayload,
  AppSettings
} from './types'

const rigApi: RigApi = {
  generate: (prompt) => ipcRenderer.invoke('rig:generate', prompt),
  cancel: (jobId) => ipcRenderer.invoke('rig:cancel', jobId),
  onProgress: (cb) => {
    const handler = (_e: Electron.IpcRendererEvent, payload: RigProgressPayload): void => cb(payload)
    ipcRenderer.on('rig:progress', handler)
    return () => ipcRenderer.removeListener('rig:progress', handler)
  },
  onDone: (cb) => {
    const handler = (_e: Electron.IpcRendererEvent, payload: RigDonePayload): void => cb(payload)
    ipcRenderer.on('rig:done', handler)
    return () => ipcRenderer.removeListener('rig:done', handler)
  },
  onError: (cb) => {
    const handler = (_e: Electron.IpcRendererEvent, payload: RigErrorPayload): void => cb(payload)
    ipcRenderer.on('rig:error', handler)
    return () => ipcRenderer.removeListener('rig:error', handler)
  },
  listOutputs: () => ipcRenderer.invoke('rig:listOutputs'),
  readSpec: (specPath) => ipcRenderer.invoke('rig:readSpec', specPath),
  openContainingFolder: (filePath) => ipcRenderer.invoke('rig:openContainingFolder', filePath),
  getSettings: () => ipcRenderer.invoke('settings:get'),
  setSettings: (partial: Partial<AppSettings>) => ipcRenderer.invoke('settings:set', partial)
}

if (process.contextIsolated) {
  try {
    contextBridge.exposeInMainWorld('electron', electronAPI)
    contextBridge.exposeInMainWorld('rigApi', rigApi)
  } catch (error) {
    console.error(error)
  }
} else {
  // @ts-ignore (define in dts)
  window.electron = electronAPI
  // @ts-ignore (define in dts)
  window.rigApi = rigApi
}
