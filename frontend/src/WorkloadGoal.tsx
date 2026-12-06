import { useState } from 'react'
import type { Comparison } from './contract'
import { numberText as fmt, policy, type Step } from './model'
import { workloadCeiling, workloadGoal } from './goalMath'
import './workloadGoal.css'

interface Props {
  comparison: Comparison
  steps: Step[]
  step: Step
  toBe: Step
  onSelect: (id: string) => void
  onEdit: () => void
}

export function WorkloadGoal({ comparison, steps, step, toBe, onSelect, onEdit }: Props) {
  const [input, setInput] = useState('')
  const amount = Number(input)
  const invalid = input !== '' && (!Number.isFinite(amount) || amount < 0)
  const result = input !== '' && !invalid ? workloadGoal(amount, comparison) : null
  const { monthly_volume: volume, hourly_cost_rub: rate } = comparison.effective_context
  const manualOnly = step.automation_policy === 'manual_only'
  const ceiling = workloadCeiling(steps, comparison, amount)

  return <details className="card workload-goal">
    <summary>Что нужно для достижения цели?</summary>
    <div className="goal-fields">
      <label>Цель по валовой экономии труда, ₽/мес.
        <input type="number" min="0" step="any" placeholder="100000" value={input} aria-invalid={invalid}
          onChange={event => setInput(event.target.value)}/>
        {invalid && <span className="field-error">Введите сумму от нуля.</span>}
      </label>
      <label>Шаг для проверки гипотезы
        <select value={step.step_id} onChange={event => onSelect(event.target.value)}>
          {steps.map(item => <option key={item.step_id} value={item.step_id}>{item.step_id.toUpperCase()} · {item.name}</option>)}
        </select>
      </label>
    </div>
    <p className="muted">Условия сравнения · {fmt(volume)} заявок/мес. · {fmt(rate)} ₽/час</p>
    <div aria-live="polite">
      {result && <>
        <p>Экономия текущего сценария · <strong>{fmt(comparison.delta.gross_labor_saving_rub_per_month)} ₽/мес.</strong>
          {' '}Осталось до цели · <strong>{fmt(result.outstandingRub)} ₽/мес.</strong></p>
        {result.outstandingRub === 0 && <p>По расчёту сценария цель достигнута.</p>}
        <p>Теоретический предел по всем шагам · <strong>{fmt(ceiling.minutes)} мин/заявку</strong>
          {' '}или <strong>{fmt(ceiling.maximumRub)} ₽/мес.</strong> Активная работа ручных шагов закреплена.</p>
        {ceiling.needsHumanReview && <p className="muted">Верхняя оценка включает всё время шагов с обязательной проверкой. В реальном сценарии часть времени займёт специалист.</p>}
        {ceiling.shortfallRub > 0 && <p><strong>Цель недостижима при этих условиях.</strong>
          {' '}Даже на теоретическом пределе не хватает {fmt(ceiling.shortfallRub)} ₽/мес.</p>}
        {rate === 0 && amount > 0
          ? <p>При нулевой ставке трудозатраты можно сократить, но денежная экономия останется нулевой.</p>
          : result.requiredMinutes === null || result.outstandingMinutes === null
            ? <p>При этих значениях требуемое сокращение выходит за диапазон расчёта.</p>
            : <>
              <p>Требуемое сокращение активной работы · <strong>{fmt(result.requiredMinutes)} мин/заявку</strong>.
                {' '}Осталось высвободить · <strong>{fmt(result.outstandingMinutes)} мин/заявку</strong>.</p>
              {rate > 0 && <p className="muted">{fmt(amount)} ₽/мес. × 60 ÷ {fmt(volume)} заявок/мес. ÷ {fmt(rate)} ₽/час.
                {' '}Сокращение очереди влияет только на цикл.</p>}
              <p>{policy[step.automation_policy]} · активная работа As-Is → To-Be ·
                {' '}<strong>{fmt(step.processing_min)} → {fmt(toBe.processing_min)} мин</strong>.</p>
              {manualOnly && <p>Активное время этого шага закреплено политикой ручного выполнения.</p>}
              {step.automation_policy === 'human_review' && <p>В гипотезе нужно сохранить время на обязательную проверку специалистом.</p>}
              {ceiling.shortfallRub === 0 && (step.automation_policy === 'human_review' && result.outstandingMinutes === toBe.processing_min && result.outstandingMinutes > 0
                ? <p>Для достижения цели только этим шагом пришлось бы убрать всё активное время. Обязательная проверка требует времени, поэтому нужен вклад других шагов.</p>
                : !manualOnly && result.outstandingMinutes > 0 && (result.outstandingMinutes > toBe.processing_min
                ? <p>Даже полное высвобождение {fmt(toBe.processing_min)} мин на этом шаге меньше остатка до цели. Проверьте вклад других шагов.</p>
                : <p>Чтобы покрыть остаток этим шагом, его активная работа должна составить
                  {' '}<strong>{fmt(toBe.processing_min - result.outstandingMinutes)} мин/заявку</strong>. Оцените достижимость по замерам.</p>))}
            </>}
      </>}
    </div>
    {result && ceiling.shortfallRub === 0 && !manualOnly && result.outstandingMinutes !== null && result.outstandingMinutes > 0 &&
      <button onClick={onEdit}>Проверить гипотезу в редакторе времени</button>}
  </details>
}
