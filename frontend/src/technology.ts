import type { StepOverride, Technology } from './contract'
import type { Step } from './model'

export type TechnologyDraft = { technology: Technology; rationale: string; human_control: string }

export function isManual(technology: Technology) {
  return technology === 'manual' || technology === 'none'
}

export function requiresControl(policy: Step['automation_policy'], technology: Technology) {
  return policy === 'human_review' && !isManual(technology)
}

export function applyTechnology(override: StepOverride, draft: TechnologyDraft): StepOverride {
  const result = { ...override, technology: draft.technology, rationale: draft.rationale.trim() }
  const control = draft.human_control.trim()
  if (control) result.human_control = control
  else delete result.human_control
  return result
}
