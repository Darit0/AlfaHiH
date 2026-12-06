// REST models derived from .agents/shared/openapi.json.
export interface AnalysisInput {
  goals?: Array<string>
}

export interface AnalysisResult {
  problems: Array<Problem>
  recommendations: Array<Recommendation>
  no_improvement_reason?: string | null
  criteria: Record<string, number | string>
}

export interface AnalysisView {
  id: string
  process_id: string
  status: "PENDING" | "PROCESSING" | "COMPLETED" | "FAILED"
  result: AnalysisResult | null
  error_message: string | null
  preview: ScenarioPreview | null
  rejected_recommendations: Array<Rejection>
}

export interface AppliedRecommendation {
  id: string
  step_ids: Array<string>
}

export interface Assumption {
  step_id: string
  metric: "processing_min" | "waiting_min"
  explanation: string
}

export interface ChatMessage {
  role: "user" | "assistant"
  content: string
}

export interface ChatProposal {
  proposal_id: string
  scenario_id: string
  step_id: string
  before: number
  after: number
  comparison: Comparison
  assumption: string
}

export interface ChatStreamInput {
  supports_proposals?: boolean
  scenario_id?: string | null
  analysis_id?: string | null
  message: string
  history?: Array<ChatMessage>
}

export interface Comparison {
  original_context: KPIParameters
  comparison_context: Record<string, unknown>
  effective_context: KPIParameters
  as_is: KPIResult
  to_be: KPIResult
  delta: Delta
}

export interface ComparisonContext {
  monthly_volume?: number
  hourly_cost_rub?: number
}

export interface Delta {
  active_saved_per_case_min: number
  cycle_saved_per_case_min: number
  monthly_labor_hours_saved: number
  gross_labor_saving_rub_per_month: number
  active_reduction_percent: number | null
  cycle_reduction_percent: number | null
}

export interface Edge {
  source: string
  target: string
}

export interface ErrorInfo {
  code: string
  message: string
  details: Array<Record<string, unknown>>
}

export interface ErrorResponse {
  error: ErrorInfo
}

export interface Graph {
  nodes: Array<Record<string, unknown>>
  edges: Array<Edge>
}

export interface GraphPatch {
  operations?: Array<PatchOperation>
}

export interface KPIParameters {
  monthly_volume: number
  hourly_cost_rub: number
}

export interface KPIResult {
  active_minutes: number
  waiting_minutes: number
  cycle_minutes: number
  monthly_labor_hours: number
  monthly_labor_cost_rub: number
}

export interface PatchOperation {
  step_id: string
  technology: Technology
  rationale: string
  processing_min?: number
  processing_factor?: number
  waiting_min?: number
  waiting_factor?: number
  processing_assumption?: string
  waiting_assumption?: string
  human_control?: string
  op: "update_step"
}

export interface Problem {
  id: string
  step_ids: Array<string>
  type: string
  severity: "low" | "medium" | "high"
  evidence: Record<string, unknown>
  description: string
}

export interface ProcessView {
  id: string
  process_id: string
  name: string
  source_data: Record<string, unknown>
  graph: Graph
  parameters: KPIParameters
  kpi: KPIResult
}

export interface Recommendation {
  id: string
  problem_ids: Array<string>
  technology: Technology
  reasoning: string
  risks: Array<string>
  limitations: Array<string>
  assumptions: Array<Assumption>
  human_control?: string | null
  proposed_changes: GraphPatch
}

export interface Rejection {
  id: string
  code: string
  message: string
}

export interface ScenarioAssumption {
  step_id: string
  metric: "processing_min" | "waiting_min"
  explanation: string
  origin: "user" | "ml"
}

export interface ScenarioEdit {
  step_overrides?: Array<StepOverride>
  comparison_context?: ComparisonContext
  reset_overrides?: boolean
  reset_context?: boolean
}

export interface ScenarioPreview {
  graph: Graph
  parameters: Record<string, unknown>
  assumptions: Array<ScenarioAssumption>
  applied_recommendations: Array<AppliedRecommendation>
  comparison: Comparison
  kpi: KPIResult
  step_decisions: Array<StepDecision>
}

export interface ScenarioSummary {
  id: string
  name: string
  updated_at: string
}

export interface ScenarioView {
  revision: string
  graph: Graph
  parameters: Record<string, unknown>
  assumptions: Array<ScenarioAssumption>
  applied_recommendations: Array<AppliedRecommendation>
  comparison: Comparison
  kpi: KPIResult
  step_decisions: Array<StepDecision>
  id: string
  process_id: string
  analysis_id: string | null
  name: string
  type: "PARAMETRIC"
}

export interface StepDecision {
  step_id: string
  technology: Technology
  rationale: string
  override_assigned: boolean
  human_control: string | null
}

export interface StepOverride {
  step_id: string
  technology: Technology
  rationale: string
  processing_min?: number
  processing_factor?: number
  waiting_min?: number
  waiting_factor?: number
  processing_assumption?: string
  waiting_assumption?: string
  human_control?: string
}

export type Technology = "manual" | "rules_api" | "rpa" | "classic_ml" | "ocr_llm_human_review" | "llm_assistant" | "template_automation" | "none"

export interface OfficialProcess {
  process_id: string
  name: string
  description?: string
  monthly_volume: number
  hourly_cost_rub: number
  steps: Array<Record<string, unknown>>
}

export interface OfficialToBe {
  scenario_id: string
  process_id: string
  name: string
  note?: string
  comparison_context?: Record<string, unknown>
  step_overrides: Array<Record<string, unknown>>
}

export interface AnalysisScenario {
  name: string
  analysis_id: string
  recommendation_ids?: Array<string> | null
}
