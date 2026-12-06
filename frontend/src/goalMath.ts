import type { Comparison } from './contract'
import type { Step } from './model'

export function workloadCeiling(steps: Step[], comparison: Comparison, targetRub: number) {
  const { monthly_volume: volume, hourly_cost_rub: rate } = comparison.effective_context
  const eligible = steps.filter(step => step.automation_policy !== 'manual_only')
  const minutes = eligible.reduce((sum, step) => sum + step.processing_min, 0)
  const maximumRub = rate === 0 ? 0 : minutes / 60 * volume * rate
  return { minutes, maximumRub, shortfallRub: Math.max(0, targetRub - maximumRub),
    needsHumanReview: eligible.some(step => step.automation_policy === 'human_review') }
}

export function workloadGoal(targetRub: number, comparison: Comparison) {
  const { monthly_volume: volume, hourly_cost_rub: rate } = comparison.effective_context
  const savedRub = comparison.delta.gross_labor_saving_rub_per_month
  const outstandingRub = Math.max(0, targetRub - savedRub)
  const minutesFor = (rubles: number) => {
    if (rubles === 0) return 0
    if (rate === 0) return null
    const minutes = rubles / volume / rate * 60
    return Number.isFinite(minutes) ? minutes : null
  }
  return {
    outstandingRub,
    requiredMinutes: minutesFor(targetRub),
    outstandingMinutes: minutesFor(outstandingRub),
  }
}
