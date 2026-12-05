from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class ProcessSnapshot:
    id: UUID
    name: str
    source_data: dict
    graph: dict
    kpi: dict


@dataclass(frozen=True)
class AnalysisRecord:
    id: UUID
    process_id: UUID
    status: str
    result: dict | None
    error_message: str | None


@dataclass(frozen=True)
class ScenarioSnapshot:
    id: UUID
    process_id: UUID
    analysis_id: UUID | None
    name: str
    type: str
    parameters: dict
    applied_recommendations: list[dict]
    kpi: dict
    updated_at: datetime
    assumptions: list[dict] = field(default_factory=list)
