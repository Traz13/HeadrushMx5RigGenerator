import { app, shell, BrowserWindow, ipcMain } from 'electron'
import { join, resolve } from 'path'
import { electronApp, optimizer, is } from '@electron-toolkit/utils'
import icon from '../../resources/icon.png?asset'
import { pythonBridge } from './pythonBridge'
import { getSettings, setSettings } from './settingsStore'
import { listOutputs, readSpec } from './fsHelpers'
import type { AppSettings } from '../preload/types'

// In dev, app.getAppPath() resolves to desktop/ (where this project's
// package.json lives) — the Python pipeline (desktop_bridge.py, Rigs/,
// OutRigs/) lives one directory up, at the repo root.
const REPO_ROOT = resolve(app.getAppPath(), '..')

let mainWindow: BrowserWindow

function createWindow(): BrowserWindow {
  const win = new BrowserWindow({
    width: 1100,
    height: 760,
    show: false,
    autoHideMenuBar: true,
    ...(process.platform === 'linux' ? { icon } : {}),
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      sandbox: false
    }
  })

  win.on('ready-to-show', () => {
    win.show()
  })

  win.webContents.setWindowOpenHandler((details) => {
    shell.openExternal(details.url)
    return { action: 'deny' }
  })

  if (is.dev && process.env['ELECTRON_RENDERER_URL']) {
    win.loadURL(process.env['ELECTRON_RENDERER_URL'])
  } else {
    win.loadFile(join(__dirname, '../renderer/index.html'))
  }

  return win
}

app.whenReady().then(() => {
  electronApp.setAppUserModelId('com.headrush.rig-generator')

  app.on('browser-window-created', (_, window) => {
    optimizer.watchWindowShortcuts(window)
  })

  ipcMain.handle('settings:get', async () => getSettings(REPO_ROOT))

  ipcMain.handle('settings:set', async (_e, partial: Partial<AppSettings>) =>
    setSettings(REPO_ROOT, partial)
  )

  ipcMain.handle('rig:generate', async (_e, prompt: string) => {
    const settings = await getSettings(REPO_ROOT)
    return pythonBridge.generate(mainWindow, prompt, {
      pythonPath: settings.pythonPath,
      repoRoot: settings.repoRoot,
      rigDir: settings.rigDir,
      outputDir: settings.outputDir,
      model: settings.model
    })
  })

  ipcMain.handle('rig:cancel', async (_e, jobId: string) => pythonBridge.cancel(jobId))

  ipcMain.handle('rig:listOutputs', async () => {
    const settings = await getSettings(REPO_ROOT)
    return listOutputs(settings.outputDir)
  })

  ipcMain.handle('rig:readSpec', async (_e, specPath: string) => readSpec(specPath))

  ipcMain.handle('rig:openContainingFolder', async (_e, filePath: string) => {
    shell.showItemInFolder(filePath)
  })

  mainWindow = createWindow()

  app.on('activate', function () {
    if (BrowserWindow.getAllWindows().length === 0) mainWindow = createWindow()
  })
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit()
  }
})

app.on('before-quit', () => {
  pythonBridge.killActive()
})
