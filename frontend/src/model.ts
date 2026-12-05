import type { ComparisonContext, Graph, OfficialToBe, ScenarioPreview, StepOverride, Technology } from './contract'

export interface Step {
  step_id: string
  name: string
  role: string
  description?: string
  action_type: string
  processing_min: number
  waiting_min: number
  error_rate?: number | null
  automation_policy: 'allow' | 'human_review' | 'manual_only'
}

export const stepsOf = (graph: Graph) => graph.nodes as unknown as Step[]
export const parametersOf = (scenario: ScenarioPreview) =>
  scenario.parameters as unknown as Omit<OfficialToBe, 'step_overrides' | 'comparison_context'> & {
    step_overrides: StepOverride[]
    comparison_context?: ComparisonContext
  }

export const numberText = (value: number) => value.toLocaleString('ru-RU', { maximumFractionDigits: 2 })
export const policy = { allow: 'Автоматизация допустима', human_review: 'Подтверждение человеком', manual_only: 'Ручное выполнение' }
export const technologies: Record<Technology, string> = {
  manual: 'Ручное выполнение',
  rules_api: 'Правила и API',
  rpa: 'RPA',
  classic_ml: 'Классическое ML',
  ocr_llm_human_review: 'OCR и LLM с проверкой человеком',
  llm_assistant: 'LLM-ассистент',
  template_automation: 'Автоматизация по шаблону',
  none: 'Без автоматизации',
}
