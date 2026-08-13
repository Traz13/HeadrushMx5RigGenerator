export interface AppSettings {
  pythonPath: string
  repoRoot: string
  rigDir: string
  outputDir: string
  model: string
}

export interface RigProgressPayload {
  jobId: string
  line: string
}

export interface RigDoneResult {
  ok: true
  rig_path: string
  spec_path: string
}

export interface RigDonePayload {
  jobId: string
  result: RigDoneResult
}

export interface RigErrorPayload {
  jobId: string
  error: string
  errorType: string
}

export interface RigOutputPair {
  name: string
  rigPath: string
  specPath: string | null
  mtimeMs: number
}

export interface RigApi {
  generate: (prompt: string) => Promise<string>
  cancel: (jobId: string) => Promise<boolean>
  onProgress: (cb: (payload: RigProgressPayload) => void) => () => void
  onDone: (cb: (payload: RigDonePayload) => void) => () => void
  onError: (cb: (payload: RigErrorPayload) => void) => () => void
  listOutputs: () => Promise<RigOutputPair[]>
  readSpec: (specPath: string) => Promise<unknown>
  openContainingFolder: (filePath: string) => Promise<void>
  getSettings: () => Promise<AppSettings>
  setSettings: (partial: Partial<AppSettings>) => Promise<AppSettings>
}
