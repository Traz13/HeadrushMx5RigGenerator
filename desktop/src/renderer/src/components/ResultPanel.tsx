import { useEffect, useState } from 'react'
import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@renderer/components/ui/card'
import { Badge } from '@renderer/components/ui/badge'
import { Tooltip, TooltipContent, TooltipTrigger } from '@renderer/components/ui/tooltip'
import type { RigDoneResult } from '../../../preload/types'

interface ChainEntry {
  kind: string
  display_name?: string
  preset_name?: string
}

interface RigSpec {
  meta?: { name?: string; author?: string; tempo?: number }
  chain?: ChainEntry[]
}

interface ResultPanelProps {
  result: RigDoneResult
}

export function ResultPanel({ result }: ResultPanelProps): React.JSX.Element {
  const [spec, setSpec] = useState<RigSpec | null>(null)
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    let cancelled = false
    window.rigApi.readSpec(result.spec_path).then((data) => {
      if (!cancelled) setSpec(data as RigSpec)
    })
    return () => {
      cancelled = true
    }
  }, [result.spec_path])

  const name = spec?.meta?.name ?? result.rig_path.split(/[/\\]/).pop()

  const copyPath = async (): Promise<void> => {
    await navigator.clipboard.writeText(result.rig_path)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle>{name}</CardTitle>
          <Badge variant="success">Rig created</Badge>
        </div>
        <CardDescription className="break-all">{result.rig_path}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => window.rigApi.openContainingFolder(result.rig_path)}
          >
            Open Containing Folder
          </Button>
          <Button size="sm" variant="outline" onClick={copyPath}>
            {copied ? 'Copied!' : 'Copy Path'}
          </Button>
          <Tooltip>
            <TooltipTrigger asChild>
              <span>
                <Button size="sm" variant="outline" disabled>
                  Send to MX5
                </Button>
              </span>
            </TooltipTrigger>
            <TooltipContent>Coming soon — auto-copy to a connected MX5</TooltipContent>
          </Tooltip>
        </div>

        {spec?.chain && spec.chain.length > 0 && (
          <div>
            <p className="mb-2 text-xs font-medium text-muted-foreground">Signal chain</p>
            <ol className="flex flex-col gap-1">
              {spec.chain.map((entry, i) => (
                <li
                  key={i}
                  className="flex items-center justify-between rounded-md border border-border bg-muted px-3 py-1.5 text-sm"
                >
                  <span>
                    <span className="text-muted-foreground">{i + 1}.</span>{' '}
                    {entry.display_name ?? entry.kind}
                  </span>
                  <span className="text-xs text-muted-foreground">{entry.kind}</span>
                </li>
              ))}
            </ol>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
