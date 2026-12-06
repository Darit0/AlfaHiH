from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas import AnalysisResult, KPIParameters, KPIResult, Technology


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AnalysisInput(InputModel):
    goals: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(default_factory=list, max_length=20)


class AnalysisScenario(InputModel):
    name: str = Field(min_length=1)
    analysis_id: UUID
    recommendation_ids: list[str] | None = None


class Edge(BaseModel):
    source: str
    target: str


class Graph(BaseModel):
    nodes: list[dict]
    edges: list[Edge]


class ProcessView(BaseModel):
    id: UUID
    process_id: str
    name: str
    source_data: dict
    graph: Graph
    parameters: KPIParameters
    kpi: KPIResult


class Delta(BaseModel):
    active_saved_per_case_min: float
    cycle_saved_per_case_min: float
    monthly_labor_hours_saved: float
    gross_labor_saving_rub_per_month: float
    active_reduction_percent: float | None
    cycle_reduction_percent: float | None


class Comparison(BaseModel):
    original_context: KPIParameters
    comparison_context: dict
    effective_context: KPIParameters
    as_is: KPIResult
    to_be: KPIResult
    delta: Delta


class StepDecision(BaseModel):
    step_id: str
    technology: Technology
    rationale: str
    override_assigned: bool
    human_control: str | None


class AppliedRecommendation(BaseModel):
    id: str
    step_ids: list[str]


class ScenarioAssumption(BaseModel):
    step_id: str
    metric: Literal["processing_min", "waiting_min"]
    explanation: str
    origin: Literal["user", "ml"]


class ScenarioPreview(BaseModel):
    graph: Graph
    parameters: dict
    assumptions: list[ScenarioAssumption]
    applied_recommendations: list[AppliedRecommendation]
    comparison: Comparison
    kpi: KPIResult
    step_decisions: list[StepDecision]


class ScenarioSummary(BaseModel):
    id: UUID
    name: str
    updated_at: datetime


class ScenarioView(ScenarioPreview):
    revision: str
    id: UUID
    process_id: UUID
    analysis_id: UUID | None
    name: str
    type: Literal["PARAMETRIC"]


class Rejection(BaseModel):
    id: str
    code: str
    message: str


class AnalysisView(BaseModel):
    id: UUID
    process_id: UUID
    status: Literal["PENDING", "PROCESSING", "COMPLETED", "FAILED"]
    result: AnalysisResult | None
    error_message: str | None
    preview: ScenarioPreview | None
    rejected_recommendations: list[Rejection]
