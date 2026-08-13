import { spawn, ChildProcess } from 'child_process'
import { createInterface } from 'readline'
import { randomUUID } from 'crypto'
import path from 'path'
import type { BrowserWindow } from 'electron'
import type { RigDoneResult } from '../preload/types'

const RESULT_PREFIX = 'RIG_RESULT_JSON:'

interface GenerateOptions {
  pythonPath: string
  repoRoot: string
  rigDir: string
  outputDir: string
  model: string
}

interface BridgeResultLine {
  ok: boolean
  rig_path?: string
  spec_path?: string
  error?: string
  error_type?: string
}

class PythonBridge {
  private activeJob: { id: string; proc: ChildProcess } | null = null

  isRunning(): boolean {
    return this.activeJob !== null
  }

  generate(win: BrowserWindow, prompt: string, options: GenerateOptions): string {
    if (this.activeJob) {
      throw new Error('A generation is already running. Cancel it or wait for it to finish.')
    }

    const jobId = randomUUID()
    const args = [
      path.join(options.repoRoot, 'desktop_bridge.py'),
      prompt,
      '--rig-dir',
      options.rigDir,
      '--output-dir',
      options.outputDir,
      '--model',
      options.model
    ]

    const proc = spawn(options.pythonPath, args, { cwd: options.repoRoot })
    this.activeJob = { id: jobId, proc }

    let resultLine: string | null = null
    let stderrBuf = ''

    if (proc.stdout) {
      createInterface({ input: proc.stdout }).on('line', (line) => {
        if (line.startsWith(RESULT_PREFIX)) {
          resultLine = line.slice(RESULT_PREFIX.length)
        } else if (!win.isDestroyed()) {
          win.webContents.send('rig:progress', { jobId, line })
        }
      })
    }

    proc.stderr?.on('data', (chunk: Buffer) => {
      stderrBuf += chunk.toString()
    })

    proc.on('close', (code) => {
      if (this.activeJob?.id === jobId) this.activeJob = null
      if (win.isDestroyed()) return

      if (resultLine) {
        try {
          const parsed = JSON.parse(resultLine) as BridgeResultLine
          if (parsed.ok && parsed.rig_path && parsed.spec_path) {
            const result: RigDoneResult = {
              ok: true,
              rig_path: parsed.rig_path,
              spec_path: parsed.spec_path
            }
            win.webContents.send('rig:done', { jobId, result })
          } else {
            win.webContents.send('rig:error', {
              jobId,
              error: parsed.error ?? 'Generation failed with no error detail.',
              errorType: parsed.error_type ?? 'UnknownError'
            })
          }
          return
        } catch {
          // fall through to generic handling below
        }
      }

      if (code === 0) {
        win.webContents.send('rig:error', {
          jobId,
          error: 'Process exited cleanly but produced no result.',
          errorType: 'UnknownError'
        })
      } else {
        const tail = stderrBuf.trim().split('\n').slice(-20).join('\n')
        win.webContents.send('rig:error', {
          jobId,
          error: tail || `Process exited with code ${code}`,
          errorType: 'ProcessError'
        })
      }
    })

    proc.on('error', (err) => {
      if (this.activeJob?.id === jobId) this.activeJob = null
      if (!win.isDestroyed()) {
        win.webContents.send('rig:error', { jobId, error: err.message, errorType: 'SpawnError' })
      }
    })

    return jobId
  }

  cancel(jobId: string): boolean {
    if (this.activeJob && this.activeJob.id === jobId) {
      this.activeJob.proc.kill()
      this.activeJob = null
      return true
    }
    return false
  }

  killActive(): void {
    if (this.activeJob) {
      this.activeJob.proc.kill()
      this.activeJob = null
    }
  }
}

export const pythonBridge = new PythonBridge()
