"""Public Pydantic contracts shared by the API and the analyzer."""

from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PrivateAttr,
    StringConstraints,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from app.domain.entities.records import ScenarioSnapshot


def nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Text must contain non-whitespace characters")
    return value


def normalize_json_integer(value: Any) -> Any:
    # Draft 2020-12 regards JSON numbers such as 1000.0 as integers.
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


Identifier = Annotated[str, StringConstraints(min_length=1)]
Explanation = Annotated[Identifier, AfterValidator(nonblank)]
NonnegativeNumber = Annotated[float, Field(ge=0)]
MonthlyVolume = Annotated[int, Field(ge=1), BeforeValidator(normalize_json_integer)]
TimeMetric = Literal["processing_min", "waiting_min"]
Operation = Literal["update_step"]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class OptionalInput(ContractModel):
    @model_validator(mode="after")
    def reject_explicit_null(self):
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"Omit {field} or supply a value")
        return self


class Technology(StrEnum):
    MANUAL = "manual"
    RULES_API = "rules_api"
    RPA = "rpa"
    CLASSIC_ML = "classic_ml"
    OCR_LLM_HUMAN_REVIEW = "ocr_llm_human_review"
    LLM_ASSISTANT = "llm_assistant"
    TEMPLATE_AUTOMATION = "template_automation"
    NONE = "none"


TechnologyValue = Annotated[Technology, Field(strict=False)]


class ComparisonContext(OptionalInput):
    monthly_volume: MonthlyVolume | SkipJsonSchema[None] = None
    hourly_cost_rub: NonnegativeNumber | SkipJsonSchema[None] = None


class KPIParameters(ContractModel):
    monthly_volume: MonthlyVolume
    hourly_cost_rub: NonnegativeNumber


class KPIResult(ContractModel):
    active_minutes: NonnegativeNumber
    waiting_minutes: NonnegativeNumber
    cycle_minutes: NonnegativeNumber
    monthly_labor_hours: NonnegativeNumber
    monthly_labor_cost_rub: NonnegativeNumber


class StepOverride(OptionalInput):
    step_id: Identifier
    technology: TechnologyValue
    rationale: Explanation
    processing_min: NonnegativeNumber | SkipJsonSchema[None] = None
    processing_factor: NonnegativeNumber | SkipJsonSchema[None] = None
    waiting_min: NonnegativeNumber | SkipJsonSchema[None] = None
    waiting_factor: NonnegativeNumber | SkipJsonSchema[None] = None
    processing_assumption: Explanation | SkipJsonSchema[None] = None
    waiting_assumption: Explanation | SkipJsonSchema[None] = None
    human_control: Explanation | SkipJsonSchema[None] = None

    @model_validator(mode="after")
    def check_time_assumptions(self) -> "StepOverride":
        for metric in ("processing", "waiting"):
            minutes = getattr(self, f"{metric}_min")
            factor = getattr(self, f"{metric}_factor")
            if minutes is not None and factor is not None:
                raise ValueError(f"Use either {metric}_min or {metric}_factor")
            if (minutes is not None or factor is not None) and not getattr(
                self, f"{metric}_assumption"
            ):
                raise ValueError(
                    f"{metric}_assumption is required when specifying {metric}_min or {metric}_factor"
                )
        return self


class PatchOperation(StepOverride):
    op: Operation


class GraphPatch(ContractModel):
    operations: list[PatchOperation] = Field(default_factory=list)


class ScenarioEdit(OptionalInput):
    step_overrides: list[StepOverride] | SkipJsonSchema[None] = None
    comparison_context: ComparisonContext | SkipJsonSchema[None] = None
    reset_overrides: bool = False
    reset_context: bool = False


class AnalysisRequest(ContractModel):
    source_data: dict[str, Any]
    graph: dict[str, Any]
    kpi: KPIResult
    constraints: dict[str, Any]
    allowed_operations: list[Operation] = Field(default_factory=lambda: ["update_step"])
    goals: list[str] = Field(default_factory=list)


class Problem(ContractModel):
    id: Identifier
    step_ids: list[Identifier] = Field(min_length=1)
    type: Identifier
    severity: Literal["low", "medium", "high"]
    evidence: dict[str, Any]
    description: Explanation


class Assumption(ContractModel):
    step_id: Identifier
    metric: TimeMetric
    explanation: Explanation


class Recommendation(ContractModel):
    id: Identifier
    problem_ids: list[Identifier] = Field(min_length=1)
    technology: TechnologyValue
    reasoning: Explanation
    risks: list[Explanation]
    limitations: list[Explanation]
    assumptions: list[Assumption]
    human_control: Explanation | None = None
    proposed_changes: GraphPatch


class AnalysisResult(ContractModel):
    problems: list[Problem]
    recommendations: list[Recommendation]
    no_improvement_reason: Explanation | None = None
    criteria: dict[str, int | float | str]


ChatText = Annotated[str, StringConstraints(min_length=1, max_length=2000), AfterValidator(nonblank)]


class ChatMessage(ContractModel):
    role: Literal["user", "assistant"]
    content: ChatText


class ChatScenario(ContractModel):
    _saved: ScenarioSnapshot | None = PrivateAttr(default=None)

    id: UUID
    name: str
    steps: list[dict[str, Any]]
    comparison_context: KPIParameters
    as_is_kpi: KPIResult
    to_be_kpi: KPIResult
    delta: dict[str, float | None]
    step_decisions: list[dict[str, Any]]
    assumptions: list[dict[str, Any]]


class ChatRequest(ContractModel):
    """Chat provider context assembled from persisted records and the client turn."""

    process_id: UUID
    source_data: dict[str, Any]
    original_kpi: KPIResult
    scenario: ChatScenario | None
    analysis_id: UUID | None
    analysis: AnalysisResult | None
    message: ChatText
    history: list[ChatMessage] = Field(max_length=20)
    supports_proposals: bool = False


class ChatStepUpdate(ContractModel):
    """A candidate for one direct active-time change, without identifiers or KPIs chosen by the provider."""

    model_config = ConfigDict(frozen=True)
    step_id: Identifier
    processing_min: NonnegativeNumber
    processing_assumption: ChatText
