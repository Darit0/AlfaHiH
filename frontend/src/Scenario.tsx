import { useEffect, useRef, useState } from 'react'
import { api, errorMessage, isStaleScenario } from './api'
import { WorkloadGoal } from './WorkloadGoal'
import { useSourceSignals } from './useSourceSignals'
import type { AnalysisView, Comparison, KPIResult, ProcessView, ScenarioEdit, ScenarioPreview, ScenarioView, StepOverride } from './contract'
import { numberText as fmt, parametersOf, policy, stepsOf, technologies, type Step } from './model'
import { applyTechnology, isManual, requiresControl, type TechnologyDraft } from './technology'

const metrics = [
  ['cycle_minutes', 'Цикл на заявку', 'мин'],
  ['monthly_labor_hours', 'Трудозатраты', 'ч/мес.'],
  ['monthly_labor_cost_rub', 'Стоимость труда', '₽/мес.'],
  ['active_minutes', 'Активная работа', 'мин'],
  ['waiting_minutes', 'Ожидание', 'мин'],
] as const

export function Metrics({ kpi, comparison }: { kpi: KPIResult; comparison?: Comparison }) {
  const saving = comparison?.delta.gross_labor_saving_rub_per_month
  return <section className="metrics" aria-label="Показатели">
    {metrics.slice(0, 3).map(([field, label, unit]) => <div className="card metric" key={field}>
      <span>{label}{unit !== 'мин' ? `, ${unit}` : ''}</span>
      <strong>{comparison && `${fmt(comparison.as_is[field])} → `}{fmt(kpi[field])}{unit === 'мин' && ' мин'}</strong>
      <small>{comparison ? 'As-Is → To-Be' : 'As-Is'}</small>
    </div>)}
    {saving === undefined ? <div className="card metric"><span>Время на заявку</span>
      <strong>{fmt(kpi.active_minutes)} + {fmt(kpi.waiting_minutes)} мин</strong><small>Работа + ожидание</small></div>
      : <div className="card metric"><span aria-label="Условная валовая экономия трудозатрат">Условная валовая экономия</span><strong>{fmt(saving)} ₽/мес.</strong>
        <small>{saving < 0 ? 'Ухудшение · стоимость выросла' : 'Только трудозатраты'}</small></div>}
  </section>
}

function DurationBar({ step, scale, label }: { step: Step; scale: number; label: string }) {
  return <span className="duration">
    <span>{label}</span>
    <span className="bar" aria-hidden="true"><i style={{ width: `${100 * step.processing_min / scale}%` }}/><i style={{ width: `${100 * step.waiting_min / scale}%` }}/></span>
    <span>{fmt(step.processing_min)} + {fmt(step.waiting_min)}</span>
  </span>
}

export function GraphPanel({ process, target, problems, stepId, onSelect }: {
  process: ProcessView; target?: ScenarioPreview; stepId: string; onSelect: (id: string) => void
  problems?: NonNullable<AnalysisView['result']>['problems']
}) {
  const steps = stepsOf(process.graph)
  const after = new Map((target ? stepsOf(target.graph) : []).map(step => [step.step_id, step]))
  const scale = Math.max(1, ...[...steps, ...after.values()].map(step => step.processing_min + step.waiting_min))
  return <section className="card graph">
    <div className="row spread"><h2>Время по шагам, мин</h2><span className="legend"><i/> Работа <i/> Ожидание</span></div>
    <div className="muted">Последовательность процесса · {steps.length} шагов · {process.graph.edges.length} связей</div>
    <ol>
      {steps.map(step => {
        const toBe = after.get(step.step_id)
        const count = problems?.filter(problem => problem.step_ids.includes(step.step_id)).length ?? 0
        return <li key={step.step_id}><button className="step" aria-pressed={stepId === step.step_id} onClick={() => onSelect(step.step_id)}>
          <span className="step-id">{step.step_id}</span><strong>{step.name}
            {count > 0 && <small className="signal-count">Сигналы As-Is · {count}</small>}</strong>
          <span><DurationBar step={step} scale={scale} label="As-Is"/>{toBe && <DurationBar step={toBe} scale={scale} label="To-Be"/>}</span>
        </button>
          {process.graph.edges.filter(edge => edge.source === step.step_id).map(edge =>
            <div className="edge" key={edge.target} title={`${edge.source} → ${edge.target}`} aria-label={`Связь ${edge.source} → ${edge.target}`}>↓</div>)}
        </li>
      })}
    </ol>
  </section>
}

export function StepIdentity({ step, index, total }: { step: Step; index: number; total: number }) {
  return <>
    <div className="row spread"><strong className="accent">{step.step_id.toUpperCase()}</strong><small>{index + 1} из {total}</small></div>
    <h2>{step.name}</h2><p className="muted">{step.role} · {policy[step.automation_policy]}</p>
  </>
}

type Mode = 'original' | 'min' | 'factor'
type Metric = 'processing' | 'waiting'
type MetricInput = { mode: Mode; value: string; reason: string }
type StepDraft = Partial<Record<Metric, MetricInput>>
type ContextDraft = { monthly_volume: string; hourly_cost_rub: string }
const metricLabels = { processing: 'Работа', waiting: 'Ожидание' }
const timeMetrics = ['processing', 'waiting'] as const

function metricInput(override: StepOverride | undefined, metric: Metric): MetricInput {
  const minutes = override?.[`${metric}_min`]
  const factor = override?.[`${metric}_factor`]
  return {
    mode: minutes !== undefined ? 'min' : factor !== undefined ? 'factor' : 'original',
    value: String(minutes ?? factor ?? ''),
    reason: override?.[`${metric}_assumption`] ?? '',
  }
}

function timeError(draft: MetricInput) {
  if (draft.mode === 'original') return ''
  if (draft.value.trim() === '' || !Number.isFinite(Number(draft.value)) || Number(draft.value) < 0) return 'Введите число от 0.'
  if (!draft.reason.trim()) return 'Укажите обоснование.'
  return ''
}

function mergeTimes(existing: StepOverride, draft: StepDraft) {
  const updated = { ...existing }
  for (const metric of timeMetrics) {
    const input = draft[metric]
    if (!input) continue
    delete updated[`${metric}_min`]
    delete updated[`${metric}_factor`]
    delete updated[`${metric}_assumption`]
    const { mode, value, reason } = input
    if (mode !== 'original') {
      updated[`${metric}_${mode}`] = Number(value)
      updated[`${metric}_assumption`] = reason.trim()
    }
  }
  return updated
}

export function Scenario({ process, saved, analysis, sourceAnalysis, selected, onSelect, onSave, onDirty, onOriginal }: {
  process: ProcessView; saved: ScenarioView; analysis?: AnalysisView; onSave: (value: ScenarioView) => void;
  selected: string; onSelect: (id: string) => void; onDirty: (dirty: boolean) => void; onOriginal: () => void
  sourceAnalysis?: AnalysisView
}) {
  const sourceSignals = useSourceSignals(process.id, sourceAnalysis, analysis)
  const selectedSignals = sourceSignals.problems?.filter(problem => problem.step_ids.includes(selected))
  const steps = stepsOf(process.graph)
  const [stale, setStale] = useState(false)
  const [reloaded, setReloaded] = useState(false)
  const [panel, setPanel] = useState<'details' | 'time' | 'technology' | 'context'>('details')
  const [stepDrafts, setStepDrafts] = useState<Record<string, StepDraft>>({})
  const [decisions, setDecisions] = useState<Map<string, Partial<TechnologyDraft>>>(() => new Map())
  const [context, setContext] = useState<Partial<ContextDraft>>()
  const [resetContext, setResetContext] = useState(false)
  const [resetSteps, setResetSteps] = useState(false)
  const [preview, setPreview] = useState<{ key: string; view?: ScenarioView; error?: string }>()
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [notice, setNotice] = useState('')
  const editButton = useRef<HTMLButtonElement>(null)
  const technologyButton = useRef<HTMLButtonElement>(null)
  const contextButton = useRef<HTMLButtonElement>(null)
  const panelTitle = useRef<HTMLHeadingElement>(null)
  const exportDialog = useRef<HTMLDialogElement>(null)
  const mounted = useRef(false)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  useEffect(() => { if (panel !== 'details') panelTitle.current?.focus() }, [panel])

  const hasStepEdits = Object.keys(stepDrafts).length > 0 || decisions.size > 0
  const dirty = resetContext || resetSteps || context !== undefined || hasStepEdits
  useEffect(() => { onDirty(dirty) }, [dirty, onDirty])
  const index = steps.findIndex(step => step.step_id === selected)
  const step = steps[index]
  const originals = saved.comparison.original_context
  const overrides = parametersOf(saved).step_overrides
  const existing = (id: string): StepOverride => {
    const source = steps.find(item => item.step_id === id)!
    return (!resetSteps && overrides.find(item => item.step_id === id)) || {
      step_id: id,
      technology: source.automation_policy === 'manual_only' ? 'manual' : 'none',
      rationale: 'Ручная настройка длительности шага.',
    }
  }
  const time = {
    processing: metricInput(existing(selected), 'processing'),
    waiting: metricInput(existing(selected), 'waiting'),
    ...stepDrafts[selected],
  }
  const stored = resetSteps ? undefined : overrides.find(item => item.step_id === selected)
  function technologyFor(id: string): TechnologyDraft {
    const override = resetSteps ? undefined : overrides.find(item => item.step_id === id)
    return {
      technology: override?.technology ?? existing(id).technology,
      rationale: override?.rationale ?? '',
      human_control: override?.human_control ?? '',
      ...decisions.get(id),
    }
  }
  const technologyDraft = technologyFor(selected)
  const controlRequired = requiresControl(step.automation_policy, technologyDraft.technology)
  const invalidDecision = steps.find(item => {
    const draft = technologyFor(item.step_id)
    return decisions.has(item.step_id) && (!draft.rationale.trim() ||
      (requiresControl(item.automation_policy, draft.technology) && !draft.human_control.trim()))
  })
  const effective = resetContext ? originals : saved.comparison.effective_context
  const contextValues = { monthly_volume: String(effective.monthly_volume), hourly_cost_rub: String(effective.hourly_cost_rub), ...context }
  const volume = Number(contextValues.monthly_volume || originals.monthly_volume)
  const rate = Number(contextValues.hourly_cost_rub || originals.hourly_cost_rub)
  const invalidContext = !!context && (!Number.isInteger(volume) || volume < 1 || !Number.isFinite(rate) || rate < 0)
  const invalidStep = Object.entries(stepDrafts).find(([, draft]) => Object.values(draft).some(input => timeError(input)))
  const edit: ScenarioEdit = {}
  if (resetSteps) edit.reset_overrides = true
  if (resetContext) edit.reset_context = true
  if (context) {
    edit.comparison_context = {}
    const previousContext = parametersOf(saved).comparison_context
    if (context.monthly_volume !== '' && (volume !== originals.monthly_volume || previousContext?.monthly_volume !== undefined)) {
      edit.comparison_context.monthly_volume = volume
    }
    if (context.hourly_cost_rub !== '' && (rate !== originals.hourly_cost_rub || previousContext?.hourly_cost_rub !== undefined)) {
      edit.comparison_context.hourly_cost_rub = rate
    }
  }
  if (hasStepEdits) {
    delete edit.reset_overrides
    const next = new Map((resetSteps ? [] : overrides).map(item => [item.step_id, item]))
    for (const [id, draft] of Object.entries(stepDrafts)) next.set(id, mergeTimes(existing(id), draft))
    for (const id of decisions.keys()) {
      next.set(id, applyTechnology(next.get(id) ?? existing(id), technologyFor(id)))
    }
    edit.step_overrides = [...next.values()]
  }
  const key = dirty && !stale && !invalidStep && !invalidDecision && !invalidContext ? JSON.stringify([saved.revision, edit]) : ''
  useEffect(() => {
    if (!key) return
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const [revision, changes] = JSON.parse(key) as [string, ScenarioEdit]
        const view = await api<ScenarioView>(`/scenarios/${saved.id}/preview`, 'POST', changes, controller.signal, revision)
        if (!controller.signal.aborted) setPreview({ key, view })
      } catch (error) {
        if (!controller.signal.aborted) {
          if (isStaleScenario(error)) setStale(true)
          else setPreview({ key, error: errorMessage(error) })
        }
      }
    }, 350)
    return () => { clearTimeout(timer); controller.abort() }
  }, [key, saved.id])

  const currentPreview = key && preview?.key === key ? preview : undefined
  const view = currentPreview?.view || saved
  const toBe = stepsOf(view.graph).find(item => item.step_id === selected)!
  const decision = view.step_decisions.find(item => item.step_id === selected)
  const linkedRecommendations = analysis?.result?.recommendations.filter(item =>
    view.applied_recommendations.some(applied => applied.id === item.id && applied.step_ids.includes(selected)))
  const excludedRecommendation = !decision?.override_assigned && analysis?.result?.recommendations.some(item =>
    item.proposed_changes.operations?.some(operation => operation.step_id === selected))

  function clearDraft() {
    setDecisions(new Map())
    setStepDrafts({}); setContext(undefined); setResetContext(false); setResetSteps(false)
    setPreview(undefined); setSaveError(''); setReloaded(false)
  }

  async function reload() {
    if (saving) return
    setSaving(true); setSaveError('')
    try {
      const fresh = await api<ScenarioView>(`/scenarios/${saved.id}`)
      if (mounted.current) {
        setPreview(undefined); setStale(false); setReloaded(true)
        onSave(fresh)
      }
    } catch (error) {
      if (mounted.current) setSaveError(errorMessage(error))
    } finally {
      if (mounted.current) setSaving(false)
    }
  }

  async function save() {
    if (!currentPreview?.view || saving) return
    setSaving(true); setSaveError('')
    try {
      const updated = await api<ScenarioView>(`/scenarios/${saved.id}`, 'PATCH', edit, undefined, currentPreview.view.revision)
      if (mounted.current) {
        onSave(updated)
        clearDraft()
        if (panel !== 'details') closePanel()
        setNotice('Правки сохранены')
      }
    } catch (error) {
      if (mounted.current) {
        if (isStaleScenario(error)) { setStale(true); setPreview(undefined) }
        else setSaveError(errorMessage(error))
      }
    } finally {
      if (mounted.current) setSaving(false)
    }
  }

  function select(id: string) {
    onSelect(id)
    setPanel('details')
  }

  function closePanel() {
    const trigger = panel === 'technology' ? technologyButton : panel === 'time' ? editButton : contextButton
    setPanel('details')
    requestAnimationFrame(() => trigger.current?.focus())
  }

  function updateTime(metric: Metric, update: Partial<MetricInput>) {
    setSaveError('')
    setStepDrafts(previous => ({ ...previous, [selected]: { ...previous[selected], [metric]: { ...time[metric], ...update } } }))
  }

  function updateTechnology(update: Partial<TechnologyDraft>) {
    setSaveError('')
    setDecisions(previous => new Map(previous).set(selected, { ...previous.get(selected), ...update }))
  }

  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(saved.parameters, null, 2)], { type: 'application/json' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `${process.process_id}-to-be.json`
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    exportDialog.current?.close()
  }

  const comparison = view.comparison
  return <section aria-label="Сравнение">
    <div className="row spread scenario-toolbar">
      <div className="row"><h2>{saved.name}</h2><span role="status" className={dirty ? 'badge draft' : 'badge saved'}>
        {dirty ? 'Черновик · не сохранён' : notice || 'Сохранён'}</span></div>
      <div className="row">
        <button onClick={() => exportDialog.current?.showModal()}>{dirty ? 'Сохранённый JSON' : 'Скачать JSON'}</button>
        {dirty && <><button disabled={saving} onClick={clearDraft}>Отменить правки</button>
          <button className="primary" disabled={!currentPreview?.view || saving} onClick={() => void save()}>{saving ? 'Сохраняем…' : 'Сохранить'}</button></>}
      </div>
    </div>
    {stale && <section className="card" role="alert">
      <strong>Сценарий изменился с момента открытия</strong>
      <p>Ваши правки остались в черновике. Загрузите обновления и сравните результат перед сохранением.</p>
      <button disabled={saving} onClick={() => void reload()}>Загрузить актуальный сценарий</button>
    </section>}
    {dirty && reloaded && !stale && <section className="card" aria-label="Повторное сравнение">
      <h3>Актуальный сценарий и ваш черновик</h3>
      <p>Загружено с сервера · {fmt(saved.comparison.effective_context.monthly_volume)} заявок/мес. · {fmt(saved.comparison.effective_context.hourly_cost_rub)} ₽/ч · экономия {fmt(saved.comparison.delta.gross_labor_saving_rub_per_month)} ₽/мес.</p>
      {currentPreview?.view && <><p>С вашими правками · {fmt(comparison.effective_context.monthly_volume)} заявок/мес. · {fmt(comparison.effective_context.hourly_cost_rub)} ₽/ч · экономия {fmt(comparison.delta.gross_labor_saving_rub_per_month)} ₽/мес.</p>
        <ul>{steps.filter(item => resetSteps || Object.hasOwn(stepDrafts, item.step_id) || decisions.has(item.step_id)).map(item => {
          const describe = (scenario: ScenarioView) => {
            const row = stepsOf(scenario.graph).find(step => step.step_id === item.step_id)!
            const choice = scenario.step_decisions.find(step => step.step_id === item.step_id)!
            const reasons = scenario.assumptions.filter(a => a.step_id === item.step_id).map(a => a.explanation)
            return [`${fmt(row.processing_min)} мин работы, ${fmt(row.waiting_min)} мин ожидания`, technologies[choice.technology], choice.rationale, choice.human_control, ...reasons].filter(Boolean).join(' · ')
          }
          return <li key={item.step_id}><strong>{item.step_id.toUpperCase()}</strong><p>Сохранено · {describe(saved)}</p><p>Черновик · {describe(view)}</p></li>
        })}</ul></>}
    </section>}
    {dirty && !stale && <p role="status" className="muted">{invalidStep ? `Заполните время и обоснование · ${invalidStep[0].toUpperCase()}`
      : invalidDecision ? `Проверьте обоснование технологии и контроль · ${invalidDecision.step_id.toUpperCase()}`
      : invalidContext ? 'Объём — целое число от 1, ставка — число от 0.' : currentPreview?.view ? 'Пересчитан предпросмотр'
      : currentPreview?.error ? 'Отображается сохранённый сценарий' : 'Пересчёт… Отображается сохранённый сценарий'}</p>}
    {(saveError || currentPreview?.error) && <p className="error" role="alert">{saveError || currentPreview?.error}</p>}
    <Metrics kpi={comparison.to_be} comparison={comparison}/>
    <WorkloadGoal comparison={comparison} steps={steps} step={step} toBe={toBe}
      onSelect={select} onEdit={() => setPanel('time')}/>
    <div className="workspace">
      <div className="comparison-results">
        <GraphPanel process={process} target={view} problems={sourceSignals.problems} stepId={selected} onSelect={select}/>
        <details className="card comparison-kpis"><summary>Все показатели и дельты</summary>
          <table><thead><tr><th scope="col">Показатель</th><th scope="col">As-Is</th><th scope="col">To-Be</th></tr></thead><tbody>
            {metrics.map(([field, label, unit]) => <tr key={field}><th scope="row">{label}, {unit}</th>
              <td>{fmt(comparison.as_is[field])}</td><td>{fmt(comparison.to_be[field])}</td></tr>)}
          </tbody></table>
          <dl className="comparison-deltas">
            <div><dt>Экономия работы</dt><dd>{fmt(comparison.delta.active_saved_per_case_min)} мин · {percent(comparison.delta.active_reduction_percent)}</dd></div>
            <div><dt>Экономия трудозатрат</dt><dd>{fmt(comparison.delta.monthly_labor_hours_saved)} ч/мес.</dd></div>
            <div><dt>Сокращение цикла</dt><dd>{fmt(comparison.delta.cycle_saved_per_case_min)} мин · {percent(comparison.delta.cycle_reduction_percent)}</dd></div>
          </dl>
        </details>
        {sourceSignals.message && <p className="muted" role="status">{sourceSignals.message}</p>}
      </div>
      <section className="card details">
        {panel === 'context' ? <>
          <div className="row spread context-heading"><h2 ref={panelTitle} tabIndex={-1}>Условия сравнения</h2><button onClick={closePanel}>Закрыть</button></div>
          <p className="blue">Применяются к As-Is и To-Be</p>
          <hr/><strong>Исходный снимок As-Is</strong>
          <p className="muted">{fmt(originals.monthly_volume)} заявок/мес. · {fmt(originals.hourly_cost_rub)} ₽/час</p>
          <button onClick={onOriginal}>Открыть исходный As-Is</button><hr/>
          <fieldset disabled={saving} className="stack">
            {(['monthly_volume', 'hourly_cost_rub'] as const).map(field => <label key={field}>
              {field === 'monthly_volume' ? 'Объём, заявок/мес.' : 'Ставка, ₽/час'}
              <input type="number" min={field === 'monthly_volume' ? 1 : 0} step={field === 'monthly_volume' ? 1 : 'any'}
                value={contextValues[field]} aria-invalid={invalidContext} onChange={event => {
                  setResetContext(false); setSaveError(''); setContext({ ...context, [field]: event.target.value })
                }}/>
            </label>)}
            <button onClick={() => { setContext(undefined); setResetContext(true); setSaveError('') }}>Вернуть исходные условия</button>
          </fieldset>
        </> : <>
          <StepIdentity step={step} index={index} total={steps.length}/>
          {!!selectedSignals?.length && <details><summary>Сигналы исходного процесса · {selectedSignals.length}</summary>
            {selectedSignals.map(problem => <p key={problem.id}>{problem.description}</p>)}
          </details>}
          <hr/>
          <div className="row times">
            <div><small>Работа</small><strong>{fmt(step.processing_min)} → {fmt(toBe.processing_min)} мин</strong></div>
            <div><small>Ожидание</small><strong>{fmt(step.waiting_min)} → {fmt(toBe.waiting_min)} мин</strong></div>
          </div>
          {view.assumptions.filter(item => item.step_id === selected && item.metric === 'waiting_min').map(item =>
            <p className="muted" key={item.metric}>{item.explanation}</p>)}
          <div className="step-edit" role="group" aria-label="Редактировать шаг">
            <strong>Редактировать шаг</strong>
            <div className="row">
              {panel !== 'time' && <button className="edit-action" ref={editButton} onClick={() => setPanel('time')}>Изменить время</button>}
              {panel !== 'technology' && <button className="edit-action" ref={technologyButton} onClick={() => setPanel('technology')}>Изменить технологию</button>}
            </div>
          </div>
          {panel === 'time' ? <>
            <div className="row spread"><h3 ref={panelTitle} tabIndex={-1}>Редактор времени</h3><button onClick={closePanel}>Закрыть</button></div>
            <fieldset disabled={saving}>
              {timeMetrics.map(metric => {
                const input = time[metric]
                const label = metricLabels[metric]
                if (metric === 'processing' && step.automation_policy === 'manual_only') return <p key={metric} className="muted">Работа фиксирована политикой ручного выполнения.</p>
                const error = Object.hasOwn(stepDrafts, selected) && timeError(input)
                return <fieldset className="stack time-field" key={metric}><legend>{label}</legend>
                  <label>Режим · {label}<select value={input.mode} onChange={event => updateTime(metric, { mode: event.target.value as Mode, value: '' })}>
                    <option value="original">Исходное значение As-Is</option><option value="min">Прямые минуты</option><option value="factor">Коэффициент от As-Is</option>
                  </select></label>
                  {input.mode !== 'original' && <>
                    <label>Значение · {label}<input type="number" min="0" step="any" value={input.value}
                      onChange={event => updateTime(metric, { value: event.target.value })}/></label>
                    {metric === 'waiting' && <small>Что изменится в очереди? Например, заявки станут разбирать каждый час или они попадут в более раннее окно отправки.</small>}
                    <label>Обоснование · {label}<textarea value={input.reason} aria-invalid={!!error && !input.reason.trim()}
                      aria-describedby={error ? `error-${metric}` : undefined} onChange={event => updateTime(metric, { reason: event.target.value })}/></label>
                    {error && <span className="field-error" id={`error-${metric}`}>{error}</span>}
                  </>}
                </fieldset>
              })}
            </fieldset>
          </> : null}
          {panel === 'technology' ? <>
            <div className="row spread"><h3 ref={panelTitle} tabIndex={-1}>Выбор технологии</h3><button onClick={closePanel}>Закрыть</button></div>
            <fieldset className="stack" disabled={saving}>
              <label>Технология<select value={technologyDraft.technology} onChange={event => {
                const technology = event.target.value as TechnologyDraft['technology']
                updateTechnology({ technology, rationale: technologyDraft.rationale === stored?.rationale ? '' : technologyDraft.rationale })
              }}>
                {(Object.entries(technologies) as [TechnologyDraft['technology'], string][])
                  .filter(([value]) => step.automation_policy !== 'manual_only' || isManual(value))
                  .map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select></label>
              <label>Обоснование технологии<textarea required value={technologyDraft.rationale}
                aria-invalid={decisions.has(selected) && !technologyDraft.rationale.trim()}
                onChange={event => updateTechnology({ rationale: event.target.value })}/></label>
              <label>Кто и как подтверждает результат{controlRequired ? ' (обязательно)' : ' (при необходимости)'}
                <textarea required={controlRequired} value={technologyDraft.human_control}
                  aria-invalid={decisions.has(selected) && controlRequired && !technologyDraft.human_control.trim()}
                  onChange={event => updateTechnology({ human_control: event.target.value })}/>
              </label>
              {view.assumptions.some(item => item.step_id === selected) &&
                <p className="muted">Проверьте, подходят ли этому решению текущие допущения о времени.</p>}
            </fieldset>
          </> : null}
          <div className="row nav-steps">
            <button disabled={index === 0} onClick={() => select(steps[index - 1].step_id)}>Предыдущий</button>
            <button disabled={index === steps.length - 1} onClick={() => select(steps[index + 1].step_id)}>Следующий</button>
          </div>
          <hr/><strong>Общие условия · As-Is и To-Be</strong>
          <p className="muted">{fmt(comparison.effective_context.monthly_volume)} заявок/мес. · {fmt(comparison.effective_context.hourly_cost_rub)} ₽/час</p>
          <button className="edit-action" ref={contextButton} onClick={() => setPanel('context')}>Изменить объём и ставку</button>
          {decision && <details open={panel === 'time' || undefined}><summary>Технология и обоснование</summary>
            <strong>{technologies[decision.technology]}</strong><p>{decision.rationale}</p>
            {decision.override_assigned && analysis?.result && !linkedRecommendations?.length &&
              <p className="muted">Решение по шагу задано аналитиком.</p>}
            {excludedRecommendation && <p>Рекомендация для шага не вошла в сохранённый сценарий.</p>}
            {decision.human_control && <p><strong>Контроль: </strong>{decision.human_control}</p>}
            {view.assumptions.filter(item => item.step_id === selected).map(item =>
              <p key={item.metric}><strong>{item.metric === 'waiting_min' ? 'Гипотеза ожидания' : 'Гипотеза работы'} · {item.origin === 'ml' ? 'анализ' : 'сценарий'}</strong><br/>{item.explanation}</p>)}
            {linkedRecommendations?.map(item => <div key={item.id}>
              {item.reasoning !== decision.rationale && <p><strong>Основание исходной рекомендации · </strong>{item.reasoning}</p>}
              {item.limitations.length > 0 && <p>Ограничения: {item.limitations.join(' · ')}</p>}
              {item.risks.length > 0 && <p>Риски: {item.risks.join(' · ')}</p>}
            </div>)}
          </details>}
        </>}
      </section>
    </div>
    <button className="reset" disabled={saving} onClick={() => {
      clearDraft(); setResetSteps(true); setResetContext(true); setPanel('details')
    }}>Сбросить сценарий</button>
    <dialog ref={exportDialog} aria-labelledby="export-heading">
      <h2 id="export-heading">Скачать сохранённый JSON</h2>
      <p>{saved.name} · {process.process_id}</p>
      <p>{fmt(saved.comparison.effective_context.monthly_volume)} заявок/мес. · {fmt(saved.comparison.effective_context.hourly_cost_rub)} ₽/час</p>
      {stepsOf(saved.graph).map(item => <p key={item.step_id}>{item.step_id.toUpperCase()} · {fmt(item.processing_min)} мин работы · {fmt(item.waiting_min)} мин ожидания</p>)}
      <div className="row"><button onClick={() => exportDialog.current?.close()}>Закрыть</button>
        <button className="primary" onClick={download}>Скачать файл</button></div>
    </dialog>
  </section>
}

function percent(value: number | null) {
  return value === null ? 'не определена' : `${fmt(value)}%${value < 0 ? ' · ухудшение' : ''}`
}
