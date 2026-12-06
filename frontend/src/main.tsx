import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import p001 from '../../datasets/processes/P001.json'
import p002 from '../../datasets/processes/P002.json'
import p003 from '../../datasets/processes/P003.json'
import { api, errorMessage } from './api'
import { Chat } from './Chat'
import type { AnalysisView, ProcessView, ScenarioSummary, ScenarioView } from './contract'
import { numberText as fmt, policy, stepsOf, technologies } from './model'
import { GraphPanel, Metrics, Scenario, StepIdentity } from './Scenario'
import './styles.css'

type Tab = 'As-Is' | 'Анализ' | 'Сравнение'
const tabKeys: Record<Tab, string> = { 'As-Is': 'as-is', 'Анализ': 'analysis', 'Сравнение': 'compare' }
const workspaceKeys = ['process', 'scenario', 'analysis', 'step', 'tab']
const lastWorkspaceKey = 'process-architect.last-workspace'

function lastWorkspace() {
  try {
    const params = new URLSearchParams(localStorage.getItem(lastWorkspaceKey) || '')
    return params.get('process') ? `?${params}` : undefined
  } catch { return undefined }
}

function defaultStep(process: ProcessView, scenario?: ScenarioView) {
  const steps = stepsOf(process.graph)
  return (scenario && steps.find(step => step.automation_policy === 'human_review')?.step_id) || steps[0].step_id
}

async function fetchAnalysis(id: string, processId: string, signal?: AbortSignal) {
  const job = await api<AnalysisView>(`/analyses/${encodeURIComponent(id)}`, 'GET', undefined, signal)
  if (job.process_id !== processId) throw new Error('Этот анализ относится к другому процессу.')
  return job
}

async function fetchScenario(id: string, processId: string, signal?: AbortSignal) {
  const saved = await api<ScenarioView>(`/scenarios/${encodeURIComponent(id)}`, 'GET', undefined, signal)
  if (saved.process_id !== processId) throw new Error('Этот сценарий относится к другому процессу.')
  return saved
}

async function readJson(file: File) {
  try {
    return JSON.parse(await file.text()) as unknown
  } catch (error) {
    throw new Error(`Не удалось прочитать JSON «${file.name}». ${errorMessage(error)}`)
  }
}

function App() {
  const [process, setProcess] = useState<ProcessView>()
  const [confirmingProposal, setConfirmingProposal] = useState(false)
  const [scenario, setScenario] = useState<ScenarioView>()
  const [savedList, setSavedList] = useState<ScenarioSummary[]>([])
  const [listError, setListError] = useState('')
  const [listAttempt, setListAttempt] = useState(0)
  const [analysis, setAnalysis] = useState<AnalysisView>()
  const [scenarioAnalysis, setScenarioAnalysis] = useState<AnalysisView>()
  const [tab, setTab] = useState<Tab>('As-Is')
  const [selected, setSelected] = useState<string[]>([])
  const [stepId, setStepId] = useState('')
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const task = useRef(false)
  const sourceInput = useRef<HTMLInputElement>(null)
  const scenarioInput = useRef<HTMLInputElement>(null)
  const title = useRef<HTMLHeadingElement>(null)
  const poll = useRef<AbortController | null>(null)

  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = '' }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const processId = process?.id
  const jobId = analysis?.id
  const linkedId = scenario?.analysis_id
  const linkedAnalysis = analysis?.id === linkedId ? analysis : scenarioAnalysis?.id === linkedId ? scenarioAnalysis : undefined
  useEffect(() => {
    if (!processId || !linkedId || linkedId === jobId) return
    const controller = new AbortController()
    fetchAnalysis(linkedId, processId, controller.signal)
      .then(job => { if (!controller.signal.aborted) setScenarioAnalysis(job) })
      .catch(failure => { if (!controller.signal.aborted) setError(errorMessage(failure)) })
    return () => controller.abort()
  }, [processId, linkedId, jobId])
  const running = analysis?.status === 'PENDING' || analysis?.status === 'PROCESSING'
  useEffect(() => {
    if (!processId || !jobId || !running) return
    const controller = new AbortController()
    poll.current = controller
    let timer: number
    async function check() {
      try {
        const job = await api<AnalysisView>(`/analyses/${jobId}`, 'GET', undefined, controller.signal)
        if (controller.signal.aborted || job.process_id !== processId) return
        setAnalysis(job)
        if (job.status === 'PENDING' || job.status === 'PROCESSING') timer = window.setTimeout(check, 2000)
        if (job.status === 'COMPLETED') setSelected(job.preview?.applied_recommendations.map(item => item.id) || [])
      } catch (failure) {
        if (!controller.signal.aborted) {
          setError(errorMessage(failure))
          setAnalysis(previous => previous?.id === jobId ? undefined : previous)
        }
      }
    }
    timer = window.setTimeout(check, 2000)
    return () => { controller.abort(); clearTimeout(timer) }
  }, [processId, jobId, running])

  useEffect(() => {
    const params = new URLSearchParams(location.search)
    const id = params.get('process')
    if (!id) return
    const controller = new AbortController()
    const { signal } = controller
    task.current = true
    setBusy('Открываем процесс…')
    async function restore() {
      const result = await api<ProcessView>(`/processes/${encodeURIComponent(id!)}`, 'GET', undefined, signal)
      const messages: string[] = []
      let saved: ScenarioView | undefined
      let job: AnalysisView | undefined
      const scenarioId = params.get('scenario')
      if (scenarioId) {
        try { saved = await fetchScenario(scenarioId, result.id, signal) }
        catch (failure) { messages.push(errorMessage(failure)) }
      }
      const analysisId = params.get('analysis') || saved?.analysis_id
      if (analysisId) {
        try { job = await fetchAnalysis(analysisId, result.id, signal) }
        catch (failure) { messages.push(errorMessage(failure)) }
      }
      if (signal.aborted) return
      const step = params.get('step')
      const tab = (Object.keys(tabKeys) as Tab[]).find(key => tabKeys[key] === params.get('tab'))
      setProcess(result); setScenario(saved); setAnalysis(job)
      setSelected(job?.preview?.applied_recommendations.map(item => item.id) || [])
      setStepId(stepsOf(result.graph).find(item => item.step_id === step)?.step_id || defaultStep(result, saved))
      setTab(tab || (saved ? 'Сравнение' : 'As-Is'))
      setError(messages.join(' · '))
    }
    void restore().catch(failure => {
      if (!signal.aborted) setError(errorMessage(failure))
    }).finally(() => {
      if (!signal.aborted) { task.current = false; setBusy('') }
    })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!processId) return
    const url = new URL(location.href)
    const state = { process: processId, scenario: scenario?.id, analysis: jobId, step: stepId, tab: tabKeys[tab] }
    for (const [key, value] of Object.entries(state)) {
      if (value) url.searchParams.set(key, value)
      else url.searchParams.delete(key)
    }
    history.replaceState(null, '', url)
    try {
      const saved = new URLSearchParams()
      for (const key of workspaceKeys) {
        const value = url.searchParams.get(key)
        if (value) saved.set(key, value)
      }
      localStorage.setItem(lastWorkspaceKey, saved.toString())
    } catch { /* A direct link still works when browser storage is disabled. */ }
  }, [processId, scenario?.id, jobId, stepId, tab])

  useEffect(() => {
    if (!processId) return
    const controller = new AbortController()
    setListError('')
    api<ScenarioSummary[]>(`/processes/${processId}/scenarios`, 'GET', undefined, controller.signal)
      .then(items => { if (!controller.signal.aborted) setSavedList(items) })
      .catch(failure => { if (!controller.signal.aborted) setListError(errorMessage(failure)) })
    return () => controller.abort()
  }, [processId, scenario?.id, scenario?.revision, listAttempt])

  useEffect(() => { title.current?.focus() }, [processId])

  async function action(label: string, operation: () => Promise<void>) {
    if (task.current) return
    task.current = true
    setBusy(label); setError('')
    try { await operation() }
    catch (failure) { setError(errorMessage(failure)) }
    finally { task.current = false; setBusy('') }
  }

  function allowReplacement() {
    return !dirty || window.confirm('Есть несохранённые правки. Закрыть текущий сценарий?')
  }

  function importProcess(read: () => Promise<unknown>) {
    void action('Импортируем процесс…', async () => {
      const result = await api<ProcessView>('/processes/import', 'POST', await read())
      setProcess(result)
      setStepId(stepsOf(result.graph)[0].step_id)
    })
  }

  function goHome() {
    if (task.current || !allowReplacement()) return
    poll.current?.abort()
    setProcess(undefined); setScenario(undefined); setAnalysis(undefined); setDirty(false)
    setSelected([]); setError(''); setTab('As-Is')
    const url = new URL(location.href)
    setSavedList([]); setListError('')
    for (const key of workspaceKeys) url.searchParams.delete(key)
    history.replaceState(null, '', url)
  }

  function openScenario(id: string) {
    if (!process || !id || !allowReplacement()) return
    void action('Открываем сценарий…', async () => {
      const saved = await fetchScenario(id, process.id)
      if (!analysis && saved.analysis_id) {
        const job = await fetchAnalysis(saved.analysis_id, process.id)
        setAnalysis(job)
        setSelected(job.preview?.applied_recommendations.map(item => item.id) || [])
      }
      setStepId(defaultStep(process, saved)); setScenario(saved); setDirty(false); setTab('Сравнение')
    })
  }

  function makeScenario(read: () => Promise<unknown>) {
    if (!process || !allowReplacement()) return
    void action('Создаём To-Be…', async () => {
      const result = await api<ScenarioView>(`/processes/${process.id}/scenarios`, 'POST', await read())
      setStepId(defaultStep(process, result)); setScenario(result); setDirty(false); setTab('Сравнение')
    })
  }

  function startAnalysis() {
    if (!process || running) return
    void action('Запускаем анализ…', async () => {
      setTab('Анализ')
      const job = await api<AnalysisView>(`/processes/${process.id}/analyses`, 'POST', {})
      setAnalysis(job)
      setSelected(job.preview?.applied_recommendations.map(item => item.id) || [])
    })
  }

  const steps = process ? stepsOf(process.graph) : []
  const index = steps.findIndex(step => step.step_id === stepId)
  const step = steps[index]
  const result = analysis?.result
  const applied = analysis?.preview?.applied_recommendations.map(item => item.id) ?? []
  const sameSelection = applied.length === selected.length && applied.every(id => selected.includes(id))
  const recent = !process && lastWorkspace()

  return <>
    <header><div className="row spread frame"><strong className="row"><span className="logo" aria-hidden="true">A</span>AI Process Architect</strong>
      {process && <button className="plain" disabled={!!busy} onClick={goHome}>К импорту процессов</button>}</div></header>
    <main className="frame">
      {busy && <p role="status" className="muted">{busy}</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {!process ? <>
        <h1 className="display" ref={title} tabIndex={-1}>Импорт процесса</h1>
        {recent && <p><a href={recent}>Вернуться к последнему процессу</a></p>}
        <div className="import-layout">
          <section className="card upload" onDragOver={event => event.preventDefault()} onDrop={event => {
            event.preventDefault()
            const file = event.dataTransfer.files[0]
            if (file) importProcess(() => readJson(file))
          }}>
            <h2>Загрузите процесс As-Is</h2>
            <p className="muted">Перетащите JSON сюда или выберите файл. Поддерживаются процессы от 1 до 30 последовательных шагов.</p>
            <button className="primary" disabled={!!busy} onClick={() => sourceInput.current?.click()}>Выбрать JSON</button>
            <input ref={sourceInput} aria-label="JSON As-Is" hidden type="file" accept=".json,application/json" onChange={event => {
              const file = event.target.files?.[0]
              event.target.value = ''
              if (file) importProcess(() => readJson(file))
            }}/>
          </section>
          <section className="card examples"><h2>Учебные примеры</h2>
            <button disabled={!!busy} onClick={() => importProcess(async () => p001)}>P001 · Корпоративная заявка</button>
            <button disabled={!!busy} onClick={() => importProcess(async () => p002)}>P002 · Ежемесячная отчётность</button>
            <button disabled={!!busy} onClick={() => importProcess(async () => p003)}>P003 · Оптимизированный запрос</button>
            <button disabled={!!busy} onClick={() => importProcess(async () => ({
              ...p001, steps: p001.steps.map((item, index) => index ? item : { ...item, processing_min: -1 }),
            }))}>Пример ошибки импорта</button>
          </section>
        </div>
      </> : <>
        <div className="row spread workspace-title">
          <div><small>{process.process_id} · Рабочая область</small><h1 ref={title} tabIndex={-1}>{process.name}</h1></div>
          <button disabled={!!busy} onClick={() => scenarioInput.current?.click()}>Импортировать To-Be</button>
          <input ref={scenarioInput} aria-label="JSON To-Be" hidden type="file" accept=".json,application/json" onChange={event => {
            const file = event.target.files?.[0]
            event.target.value = ''
            if (file) makeScenario(() => readJson(file))
          }}/>
        </div>
        {listError ? <p role="status">Не удалось загрузить список сценариев. {listError} <button onClick={() => setListAttempt(value => value + 1)}>Повторить</button></p>
          : savedList.length > 0 && <label>Сохранённые сценарии процесса
            <select value={scenario?.id || ''} disabled={!!busy} onChange={event => openScenario(event.target.value)}>
              <option value="" disabled>Выбрать сценарий</option>
              {savedList.map(item => <option key={item.id} value={item.id}>{item.name} · {new Date(item.updated_at).toLocaleString('ru-RU')} · {item.id.slice(0, 8)}</option>)}
            </select>
          </label>}
        <nav className="row" aria-label="Рабочая область">
          {(['As-Is', 'Анализ', 'Сравнение'] as const).map(item =>
            <button key={item} aria-current={tab === item ? 'page' : undefined}
              onClick={() => setTab(item)}>{item}</button>)}
          {dirty && tab !== 'Сравнение' && <span className="badge draft">Есть несохранённые правки в сравнении</span>}
        </nav>

        {tab === 'As-Is' && <>
          <div className="row spread scenario-toolbar"><h2>Исходный процесс As-Is</h2>
            {result || running
              ? <button className="primary" onClick={() => setTab('Анализ')}>{running ? 'Анализ выполняется…' : 'Открыть результат анализа'}</button>
              : <button className="primary" disabled={!!busy} onClick={startAnalysis}>Запустить анализ</button>}</div>
          <Metrics kpi={process.kpi}/>
          <div className="workspace">
            <GraphPanel process={process} problems={result?.problems} stepId={stepId} onSelect={setStepId}/>
            <section className="card details">
              {step && <><StepIdentity step={step} index={index} total={steps.length}/>
                <p>{step.description}</p><p>Доля ошибок: {step.error_rate == null ? 'неизвестна' : `${fmt(step.error_rate * 100)}%`}</p></>}
              {result?.problems.filter(problem => problem.step_ids.includes(stepId)).map(problem =>
                <p className="step-finding" key={problem.id}>{problem.description}</p>)}
              <hr/><strong>Исходные условия</strong>
              <p>{fmt(process.parameters.monthly_volume)} заявок/мес. · {fmt(process.parameters.hourly_cost_rub)} ₽/час</p>
            </section>
          </div>
        </>}

        {tab === 'Анализ' && <>
          {running && <p role="status">Анализ выполняется…</p>}
          {analysis?.status === 'FAILED' && <p role="alert" className="error">{analysis.error_message || 'Не удалось выполнить анализ.'}</p>}
          {!running && !result && <button className="primary" disabled={!!busy} onClick={startAnalysis}>{analysis?.status === 'FAILED' || error ? 'Повторить анализ' : 'Запустить анализ'}</button>}
          {analysis && result && <div className="workspace">
            <section className="stack">
              {result.problems.length > 0 && <section className="card"><h2>Сигналы по шагам</h2>
                {result.problems.map(item => <article key={item.id}>
                  <strong>{item.step_ids.map(id => id.toUpperCase()).join(', ')} · {item.description}</strong>
                  <p className="muted">{Object.entries(item.evidence).map(([field, value]) => `${evidenceLabel(field)}: ${typeof value === 'number' ? fmt(value) : String(value)}`).join(' · ')}</p>
                  <button onClick={() => { setStepId(item.step_ids[0]); setTab('As-Is') }}>Открыть шаг {item.step_ids[0].toUpperCase()}</button>
                </article>)}
              </section>}
              <section className="card"><h2>{result.recommendations.length ? 'Рекомендации' : 'Рекомендаций нет'}</h2>
                {result.no_improvement_reason && <p>{result.no_improvement_reason}</p>}
                {result.recommendations.map(item => {
                  const rejection = analysis.rejected_recommendations.find(candidate => candidate.id === item.id)
                  return <article key={item.id}>
                    <label className="row check">
                      <input type="checkbox" checked={selected.includes(item.id)} disabled={!!busy} onChange={event =>
                        setSelected(previous => event.target.checked ? [...previous, item.id] : previous.filter(id => id !== item.id))}/>
                      <strong>{item.proposed_changes.operations?.map(operation => operation.step_id.toUpperCase()).join(', ')} · {technologies[item.technology]}</strong>
                    </label>
                    <p>{item.reasoning}</p>
                    {item.human_control && <p><strong>Контроль: </strong>{item.human_control}</p>}
                    {item.assumptions.map(item => <p key={`${item.step_id}-${item.metric}`}>
                      <strong>{item.metric === 'waiting_min' ? 'Гипотеза ожидания' : 'Гипотеза работы'} · {item.step_id.toUpperCase()}: </strong>{item.explanation}</p>)}
                    {item.limitations.length > 0 && <p>Ограничения: {item.limitations.join(' · ')}</p>}
                    {item.risks.length > 0 && <p>Риски: {item.risks.join(' · ')}</p>}
                    {rejection && <p className="field-error">Автоматически отклонено: {rejection.message}</p>}
                  </article>
                })}
                <details open={!result.recommendations.length || undefined}><summary>Пороги анализа</summary>
                  {Object.entries(result.criteria).map(([field, value]) => <p key={field}>{evidenceLabel(field)}: {typeof value === 'number' ? fmt(value) : value}</p>)}
                </details>
              </section>
            </section>
            <aside className="card details">
              <span className="badge saved">Анализ завершён</span>
              {sameSelection ? <>
                <h2>{fmt(analysis.preview?.kpi.cycle_minutes ?? process.kpi.cycle_minutes)} мин</h2>
                <p className="muted">{analysis.preview ? 'Цикл с выбранными рекомендациями' : 'Время цикла As-Is'}</p>
              </> : <p role="status">Выбор изменён. Создайте To-Be, чтобы увидеть показатели для этого набора.</p>}
              <p>{result.problems.length} сигналов · выбрано {selected.length} из {result.recommendations.length}</p>
              {result.recommendations.length > 0 && <p>Выберите технологии. В сравнении задайте минуты работы и ожидания, если для них есть обоснование.</p>}
              <button className="primary" disabled={!!busy} onClick={() => makeScenario(async () => ({
                name: selected.length ? `Сценарий по рекомендациям · ${selected.length}` : 'Ручной сценарий To-Be',
                analysis_id: analysis.id, recommendation_ids: selected,
              }))}>{selected.length ? 'Создать To-Be' : 'Создать To-Be без рекомендаций'}</button>
              <button className="plain" disabled={!!busy} onClick={startAnalysis}>Повторить анализ</button>
            </aside>
          </div>}
        </>}

        {tab === 'Сравнение' && !scenario && <section className="card comparison-start">
          <h2>С какого сценария начать?</h2>
          <p>Выберите рекомендации в анализе или загрузите готовый JSON To-Be для этого процесса.</p>
          <div className="row">
            <button className="primary" disabled={!!busy} onClick={result || running ? () => setTab('Анализ') : startAnalysis}>
              {result ? 'Выбрать рекомендации' : running ? 'Перейти к анализу' : 'Запустить анализ'}</button>
            <button disabled={!!busy} onClick={() => scenarioInput.current?.click()}>Выбрать файл To-Be</button>
          </div>
        </section>}
        {scenario && <div hidden={tab !== 'Сравнение'} inert={confirmingProposal}><Scenario key={scenario.id} process={process} saved={scenario}
          selected={stepId} onSelect={setStepId} sourceAnalysis={analysis} analysis={linkedAnalysis} onSave={updated => setScenario(previous => previous?.id === updated.id ? updated : previous)} onDirty={setDirty}
          onOriginal={() => setTab('As-Is')}/></div>}

        <Chat key={`${process.id}/${scenario?.id ?? ''}`} processId={process.id} scenarioId={scenario?.id} dirty={dirty || !!busy} onConfirming={setConfirmingProposal}
          onConfirm={updated => setScenario(previous => previous?.id === updated.id ? updated : previous)}
          analysisId={analysis?.status === 'COMPLETED' ? analysis.id : undefined}/>
      </>}
    </main>
  </>
}

function evidenceLabel(key: string) {
  const labels: Record<string, string> = {
    processing_min: 'Работа, мин', waiting_min: 'Ожидание, мин', error_rate: 'Доля ошибок',
    monthly_volume: 'Объём, заявок/мес.', monthly_labor_hours: 'Нагрузка, ч/мес.',
    monthly_review_threshold_hours: 'Порог исследования нагрузки, ч/мес.',
    active_threshold_min: 'Порог работы, мин', waiting_threshold_min: 'Порог ожидания, мин', error_rate_threshold: 'Порог доли ошибок',
    threshold_min: 'Порог, мин', threshold: 'Порог', waiting_to_active_ratio: 'Порог отношения ожидания к работе',
    waiting_to_active_ratio_threshold: 'Порог отношения ожидания к работе', processing_factor_for_pilot: 'Коэффициент работы для пилота',
    waiting_factor_for_pilot: 'Коэффициент ожидания для пилота', method: 'Метод', effect: 'Эффект', goals: 'Цели',
  }
  return labels[key] ?? key
}

createRoot(document.getElementById('root')!).render(<App/>)
