import { useState } from 'react'
import { Button } from '@renderer/components/ui/button'
import { Textarea } from '@renderer/components/ui/textarea'
import { Select } from '@renderer/components/ui/select'
import { Input } from '@renderer/components/ui/input'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { ProgressPanel } from '@renderer/components/ProgressPanel'
import { ResultPanel } from '@renderer/components/ResultPanel'
import { useJobStore } from '@renderer/stores/useJobStore'
import { useSettingsStore } from '@renderer/stores/useSettingsStore'

const MODEL_OPTIONS = ['gpt-5-mini', 'gpt-5']

export function GenerateScreen(): React.JSX.Element {
  const [prompt, setPrompt] = useState('')
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const { jobId, status, lines, result, error, startJob, reset } = useJobStore()
  const { settings, update } = useSettingsStore()

  const running = status === 'running'

  const handleGenerate = async (): Promise<void> => {
    if (!prompt.trim() || running) return
    const newJobId = await window.rigApi.generate(prompt.trim())
    startJob(newJobId)
  }

  const handleCancel = async (): Promise<void> => {
    if (jobId) await window.rigApi.cancel(jobId)
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle>Generate a rig</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <Textarea
            rows={4}
            placeholder='e.g. "warm clean tone with a slapback delay and a bit of spring reverb"'
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            disabled={running}
          />

          <button
            type="button"
            onClick={() => setAdvancedOpen((v) => !v)}
            className="self-start text-xs text-muted-foreground underline-offset-2 hover:underline"
          >
            {advancedOpen ? 'Hide' : 'Show'} advanced options
          </button>

          {advancedOpen && settings && (
            <div className="grid grid-cols-2 gap-3">
              <label className="flex flex-col gap-1 text-xs text-muted-foreground">
                Model
                <Select
                  value={settings.model}
                  disabled={running}
                  onChange={(e) => update({ model: e.target.value })}
                >
                  {MODEL_OPTIONS.map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </Select>
              </label>
              <label className="flex flex-col gap-1 text-xs text-muted-foreground">
                Rig template directory
                <Input
                  value={settings.rigDir}
                  disabled={running}
                  onChange={(e) => update({ rigDir: e.target.value })}
                />
              </label>
              <label className="col-span-2 flex flex-col gap-1 text-xs text-muted-foreground">
                Output directory
                <Input
                  value={settings.outputDir}
                  disabled={running}
                  onChange={(e) => update({ outputDir: e.target.value })}
                />
              </label>
            </div>
          )}

          <div className="flex justify-end">
            <Button onClick={handleGenerate} disabled={running || !prompt.trim()}>
              {running ? 'Generating...' : 'Generate'}
            </Button>
          </div>
        </CardContent>
      </Card>

      {status !== 'idle' && <ProgressPanel status={status} lines={lines} onCancel={handleCancel} />}

      {status === 'error' && error && (
        <Card className="border-destructive">
          <CardContent className="flex flex-col gap-2 pt-4 text-sm text-destructive">
            <p className="font-medium">{error.type}</p>
            <p className="whitespace-pre-wrap font-mono text-xs">{error.message}</p>
            <Button size="sm" variant="outline" className="self-start" onClick={reset}>
              Dismiss
            </Button>
          </CardContent>
        </Card>
      )}

      {status === 'done' && result && <ResultPanel result={result} />}
    </div>
  )
}
