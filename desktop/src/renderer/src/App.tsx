import { useEffect } from 'react'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@renderer/components/ui/tabs'
import { TooltipProvider } from '@renderer/components/ui/tooltip'
import { StatusBadge } from '@renderer/components/StatusBadge'
import { GenerateScreen } from '@renderer/screens/GenerateScreen'
import { HistoryScreen } from '@renderer/screens/HistoryScreen'
import { SettingsScreen } from '@renderer/screens/SettingsScreen'
import { useSettingsStore } from '@renderer/stores/useSettingsStore'
import { useRigEvents } from '@renderer/hooks/useRigEvents'

function App(): React.JSX.Element {
  const load = useSettingsStore((s) => s.load)
  const settings = useSettingsStore((s) => s.settings)

  useRigEvents()

  useEffect(() => {
    load()
  }, [load])

  return (
    <TooltipProvider delayDuration={200}>
      <div className="mx-auto flex h-full max-w-2xl flex-col gap-4 p-6">
        <header className="flex items-center justify-between">
          <div>
            <h1 className="text-lg font-semibold">MX5 Rig Generator</h1>
            <p className="text-xs text-muted-foreground">Prompt-to-rig for the HeadRush MX5</p>
          </div>
          <StatusBadge />
        </header>

        {!settings ? (
          <p className="text-sm text-muted-foreground">Loading...</p>
        ) : (
          <Tabs defaultValue="generate">
            <TabsList>
              <TabsTrigger value="generate">Generate</TabsTrigger>
              <TabsTrigger value="history">History</TabsTrigger>
              <TabsTrigger value="settings">Settings</TabsTrigger>
            </TabsList>
            <TabsContent value="generate">
              <GenerateScreen />
            </TabsContent>
            <TabsContent value="history">
              <HistoryScreen />
            </TabsContent>
            <TabsContent value="settings">
              <SettingsScreen />
            </TabsContent>
          </Tabs>
        )}
      </div>
    </TooltipProvider>
  )
}

export default App
