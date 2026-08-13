import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@renderer/components/ui/card'
import { Input } from '@renderer/components/ui/input'
import { useSettingsStore } from '@renderer/stores/useSettingsStore'

export function SettingsScreen(): React.JSX.Element {
  const { settings, update } = useSettingsStore()

  if (!settings) {
    return <p className="text-sm text-muted-foreground">Loading settings...</p>
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Settings</CardTitle>
        <CardDescription>Stored locally and reused for every generation.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Python executable
          <Input
            value={settings.pythonPath}
            onChange={(e) => update({ pythonPath: e.target.value })}
          />
          <span>
            Must have this project&apos;s dependencies (openai, python-dotenv) installed. Defaults
            to whatever &quot;python&quot; resolves to on PATH.
          </span>
        </label>

        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Rig template directory
          <Input value={settings.rigDir} onChange={(e) => update({ rigDir: e.target.value })} />
        </label>

        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Output directory
          <Input value={settings.outputDir} onChange={(e) => update({ outputDir: e.target.value })} />
        </label>

        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Default model
          <Input value={settings.model} onChange={(e) => update({ model: e.target.value })} />
        </label>
      </CardContent>
    </Card>
  )
}
