import { useEffect } from 'react'
import { useJobStore } from '@renderer/stores/useJobStore'

// Subscribed once at the app root (not inside a tab) so progress/result
// events are never missed just because the user switched tabs mid-run.
export function useRigEvents(): void {
  const addLine = useJobStore((s) => s.addLine)
  const finish = useJobStore((s) => s.finish)
  const fail = useJobStore((s) => s.fail)

  useEffect(() => {
    const offProgress = window.rigApi.onProgress(({ jobId, line }) => addLine(jobId, line))
    const offDone = window.rigApi.onDone(({ jobId, result }) => finish(jobId, result))
    const offError = window.rigApi.onError(({ jobId, error, errorType }) =>
      fail(jobId, error, errorType)
    )
    return () => {
      offProgress()
      offDone()
      offError()
    }
  }, [addLine, finish, fail])
}
