import path from 'path'
import type { AppSettings } from '../preload/types'

// electron-store v11 is ESM-only; dynamic import() is the documented way to
// consume it from a CJS Electron main bundle.
type StoreInstance = {
  get: <K extends keyof AppSettings>(key: K) => AppSettings[K]
  set: <K extends keyof AppSettings>(key: K, value: AppSettings[K]) => void
  store: AppSettings
}

let storePromise: Promise<StoreInstance> | null = null

function defaults(repoRoot: string): AppSettings {
  return {
    pythonPath: 'python',
    repoRoot,
    rigDir: path.join(repoRoot, 'Rigs'),
    outputDir: path.join(repoRoot, 'OutRigs'),
    model: 'gpt-5-mini'
  }
}

async function getStore(repoRoot: string): Promise<StoreInstance> {
  if (!storePromise) {
    storePromise = (async () => {
      const { default: Store } = await import('electron-store')
      return new Store<AppSettings>({ defaults: defaults(repoRoot) }) as unknown as StoreInstance
    })()
  }
  return storePromise
}

export async function getSettings(repoRoot: string): Promise<AppSettings> {
  const store = await getStore(repoRoot)
  return store.store
}

export async function setSettings(
  repoRoot: string,
  partial: Partial<AppSettings>
): Promise<AppSettings> {
  const store = await getStore(repoRoot)
  for (const [key, value] of Object.entries(partial)) {
    if (value !== undefined) {
      store.set(key as keyof AppSettings, value as never)
    }
  }
  return store.store
}
