import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { workloadCeiling, workloadGoal } from '../src/goalMath.ts'

function comparison({ rate = 1200, volume = 1000, savedRub = 0, cycleSaved = 0 } = {}) {
  return {
    effective_context: { hourly_cost_rub: rate, monthly_volume: volume },
    delta: { gross_labor_saving_rub_per_month: savedRub, cycle_saved_per_case_min: cycleSaved },
  }
}

test('P001 requires five active minutes per application for a 100,000 RUB monthly target', () => {
  const goal = workloadGoal(100000, comparison())
  assert.deepEqual(goal, { requiredMinutes: 5, outstandingMinutes: 5, outstandingRub: 100000 })
  assert.deepEqual(workloadGoal(100000, comparison({ cycleSaved: 10 })), goal)
})

test('remaining work follows the active savings in the current comparison, including deterioration', () => {
  assert.equal(workloadGoal(100000, comparison({ savedRub: 60000 })).outstandingMinutes, 2)
  assert.equal(workloadGoal(100000, comparison({ savedRub: -20000 })).outstandingMinutes, 6)
  assert.equal(workloadGoal(100000, comparison({ savedRub: 120000 })).outstandingMinutes, 0)
  assert.equal(workloadGoal(0, comparison({ savedRub: -20000 })).outstandingMinutes, 1)
})

test('zero hourly cost prevents a positive monetary target, while a zero target is already met', () => {
  assert.deepEqual(workloadGoal(100000, comparison({ rate: 0 })), {
    requiredMinutes: null, outstandingMinutes: null, outstandingRub: 100000,
  })
  assert.deepEqual(workloadGoal(0, comparison({ rate: 0 })), {
    requiredMinutes: 0, outstandingMinutes: 0, outstandingRub: 0,
  })
})

test('uses effective scenario volume and hourly cost', () => {
  assert.equal(workloadGoal(100000, comparison({ volume: 2000, rate: 2400 })).requiredMinutes, 1.25)
})

test('P001 ceiling excludes fixed manual work and uses the effective context', () => {
  const { steps } = JSON.parse(readFileSync(new URL('../../datasets/processes/P001.json', import.meta.url), 'utf8'))
  const target = 1000000
  const expected = { minutes: 43, maximumRub: 860000, shortfallRub: 140000, needsHumanReview: true }
  assert.deepEqual(workloadCeiling(steps, comparison(), target), expected)
  assert.deepEqual(workloadCeiling(steps, comparison({ savedRub: 60000, cycleSaved: 10 }), target), expected)
  assert.equal(workloadCeiling(steps, comparison({ volume: 2000 }), target).shortfallRub, 0)
  assert.equal(workloadCeiling(steps, comparison({ rate: 0 }), target).shortfallRub, target)
  assert.equal(workloadCeiling(steps, comparison(), 860000).shortfallRub, 0)
})
