import { useEffect, useRef, useState } from 'react'
import { Progress } from '@renderer/components/ui/progress'
import { Button } from '@renderer/components/ui/button'
import { cn } from '@renderer/lib/utils'
import { STAGE_LABELS, currentStage } from '@renderer/lib/progress'
import type { JobStatus } from '@renderer/stores/useJobStore'

interface ProgressPanelProps {
  status: JobStatus
  lines: string[]
  onCancel: () => void
}

export function ProgressPanel({ status, lines, onCancel }: ProgressPanelProps): React.JSX.Element {
  const [logOpen, setLogOpen] = useState(false)
  const logRef = useRef<HTMLDivElement>(null)
  const stage = status === 'done' ? 4 : currentStage(lines)

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight
  }, [lines])

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-border bg-card p-4">
      <div className="flex items-center justify-between">
        <span className="text-sm font-medium">
          {status === 'running' ? 'Generating...' : status === 'done' ? 'Done' : 'Idle'}
        </span>
        {status === 'running' && (
          <Button size="sm" variant="destructive" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>

      <Progress value={(stage / 4) * 100} />

      <ol className="grid grid-cols-4 gap-2 text-xs">
        {STAGE_LABELS.map((label, i) => {
          const n = i + 1
          const active = n <= stage
          return (
            <li
              key={label}
              className={cn(
                'rounded-md border px-2 py-1.5 text-center',
                active
                  ? 'border-primary bg-primary/10 text-foreground'
                  : 'border-border text-muted-foreground'
              )}
            >
              {label}
            </li>
          )
        })}
      </ol>

      <div>
        <button
          type="button"
          onClick={() => setLogOpen((v) => !v)}
          className="text-xs text-muted-foreground underline-offset-2 hover:underline"
        >
          {logOpen ? 'Hide' : 'Show'} raw log ({lines.length} lines)
        </button>
        {logOpen && (
          <div
            ref={logRef}
            className="mt-2 max-h-64 overflow-y-auto rounded-md bg-muted p-2 font-mono text-xs text-muted-foreground"
          >
            {lines.map((line, i) => (
              <div key={i}>{line}</div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
