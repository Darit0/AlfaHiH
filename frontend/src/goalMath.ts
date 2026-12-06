import type { Comparison } from './contract'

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
