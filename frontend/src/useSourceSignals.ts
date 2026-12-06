import { useEffect, useState } from 'react'
import { api, errorMessage } from './api'
import type { AnalysisView, Problem } from './contract'

export function useSourceSignals(processId: string, current?: AnalysisView, linked?: AnalysisView) {
  const known = [current, linked].find(job => job?.process_id === processId && job.status === 'COMPLETED' && job.result)
  const [stored, setStored] = useState<{ processId: string; problems?: Problem[]; message?: string }>()
  useEffect(() => {
    if (known) return
    const controller = new AbortController()
    api<Problem[] | null>(`/processes/${processId}/analysis-signals`, 'GET', undefined, controller.signal)
      .then(problems => {
        if (!controller.signal.aborted) setStored(problems
          ? { processId, problems }
          : { processId, message: 'Чтобы увидеть сигналы исходного процесса, запустите анализ на вкладке «Анализ».' })
      })
      .catch(error => {
        if (!controller.signal.aborted) setStored({ processId, message: `Не удалось загрузить сигналы As-Is. ${errorMessage(error)}` })
      })
    return () => controller.abort()
  }, [processId, known?.id])
  const result: { problems?: Problem[]; message?: string } =
    known?.result ? { problems: known.result.problems } : stored?.processId === processId ? stored : {}
  return { ...result, message: result.problems?.length === 0 ? 'Анализ не выявил сигналов в исходном процессе.' : result.message }
}
