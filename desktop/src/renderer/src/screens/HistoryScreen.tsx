import { useEffect, useState } from 'react'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent } from '@renderer/components/ui/card'
import { ResultPanel } from '@renderer/components/ResultPanel'
import type { RigOutputPair, RigDoneResult } from '../../../preload/types'

export function HistoryScreen(): React.JSX.Element {
  const [outputs, setOutputs] = useState<RigOutputPair[]>([])
  const [loading, setLoading] = useState(true)
  const [selected, setSelected] = useState<RigOutputPair | null>(null)

  const refresh = async (): Promise<void> => {
    setLoading(true)
    const results = await window.rigApi.listOutputs()
    setOutputs(results)
    setLoading(false)
  }

  useEffect(() => {
    refresh()
  }, [])

  if (loading) {
    return <p className="text-sm text-muted-foreground">Loading history...</p>
  }

  if (outputs.length === 0) {
    return (
      <Card>
        <CardContent className="pt-4 text-sm text-muted-foreground">
          No rigs generated yet. Head to the Generate tab to create your first one.
        </CardContent>
      </Card>
    )
  }

  const selectedResult: RigDoneResult | null =
    selected && selected.specPath
      ? { ok: true, rig_path: selected.rigPath, spec_path: selected.specPath }
      : null

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <p className="text-sm text-muted-foreground">{outputs.length} rig(s) in your output folder</p>
        <Button size="sm" variant="outline" onClick={refresh}>
          Refresh
        </Button>
      </div>

      <div className="flex flex-col gap-2">
        {outputs.map((item) => (
          <button
            key={item.rigPath}
            type="button"
            onClick={() => setSelected(item)}
            className="flex items-center justify-between rounded-md border border-border bg-card px-3 py-2 text-left text-sm hover:bg-accent"
          >
            <span>{item.name.replaceAll('_', ' ')}</span>
            <span className="text-xs text-muted-foreground">
              {new Date(item.mtimeMs).toLocaleString()}
            </span>
          </button>
        ))}
      </div>

      {selectedResult && <ResultPanel result={selectedResult} />}
    </div>
  )
}
