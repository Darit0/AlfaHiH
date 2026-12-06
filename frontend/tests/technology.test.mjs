import assert from 'node:assert/strict'
import { test } from 'node:test'
import { applyTechnology, isManual, requiresControl } from '../src/technology.ts'

test('changing a technology keeps numeric assumptions and the original override intact', () => {
  const original = Object.freeze({
    step_id: 'records', technology: 'ocr_llm_human_review', rationale: 'Read scans',
    processing_factor: 0.75, processing_assumption: 'Use pilot timing',
    waiting_min: 20, waiting_assumption: 'Change the review schedule',
    human_control: 'Reviewer checks the scanned page',
  })
  const updated = applyTechnology(original, {
    technology: 'rules_api', rationale: ' Compare typed fields ',
    human_control: ' Analyst checks rule exceptions ',
  })
  assert.deepEqual(JSON.parse(JSON.stringify(updated)), {
    ...original, technology: 'rules_api', rationale: 'Compare typed fields',
    human_control: 'Analyst checks rule exceptions',
  })
  assert.equal(original.technology, 'ocr_llm_human_review')
})

test('an empty optional control is omitted from exported parameters', () => {
  const original = { step_id: 'verify', technology: 'rules_api', rationale: 'Validate fields', human_control: 'Reviewer' }
  assert.deepEqual(applyTechnology(original, { technology: 'manual', rationale: 'Manual review', human_control: ' ' }),
    { step_id: 'verify', technology: 'manual', rationale: 'Manual review' })
})

test('manual policies offer manual and none, human review requires control for automated technologies', () => {
  for (const technology of ['manual', 'none']) {
    assert.equal(isManual(technology), true)
    assert.equal(requiresControl('human_review', technology), false)
  }
  for (const technology of ['rules_api', 'rpa', 'classic_ml', 'ocr_llm_human_review', 'llm_assistant', 'template_automation']) {
    assert.equal(isManual(technology), false)
    assert.equal(requiresControl('human_review', technology), true)
    assert.equal(requiresControl('allow', technology), false)
  }
})
