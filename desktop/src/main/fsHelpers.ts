import { promises as fs } from 'fs'
import path from 'path'
import type { RigOutputPair } from '../preload/types'

export async function listOutputs(outputDir: string): Promise<RigOutputPair[]> {
  let entries: string[]
  try {
    entries = await fs.readdir(outputDir)
  } catch {
    return []
  }

  const rigFiles = entries.filter((f) => f.toLowerCase().endsWith('.rig'))
  const pairs: RigOutputPair[] = []

  for (const rigFile of rigFiles) {
    const name = rigFile.slice(0, -4)
    const rigPath = path.join(outputDir, rigFile)
    const specCandidate = path.join(outputDir, `${name}.spec.json`)

    let specPath: string | null = null
    try {
      await fs.access(specCandidate)
      specPath = specCandidate
    } catch {
      specPath = null
    }

    const stat = await fs.stat(rigPath)
    pairs.push({ name, rigPath, specPath, mtimeMs: stat.mtimeMs })
  }

  pairs.sort((a, b) => b.mtimeMs - a.mtimeMs)
  return pairs
}

export async function readSpec(specPath: string): Promise<unknown> {
  const raw = await fs.readFile(specPath, 'utf-8')
  return JSON.parse(raw)
}
