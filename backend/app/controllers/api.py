from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Header, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from app.application import analyses, processes, scenarios
from app.application.storage import Storage
from app.controllers.dto import AnalysisInput, AnalysisScenario, AnalysisView, Comparison, ProcessView, ScenarioSummary, ScenarioView
from app.infrastructure.persistence.repository import get_repository
from app.schemas import GraphPatch, KPIResult, Problem, ScenarioEdit


router = APIRouter(prefix="/api/v1")
Database = Annotated[Storage, Depends(get_repository)]
Revision = Annotated[str | None, Header(alias="X-Scenario-Revision", description="Версия сохранённого сценария, на которой построен черновик.")]


@router.post("/processes/import", status_code=201, response_model=ProcessView)
def import_process(payload: Annotated[dict, Body()], session: Database):
    return processes.import_process(session, payload)


@router.get("/processes/{id}", response_model=ProcessView)
def get_process(id: UUID, session: Database):
    return processes.get_process(session, id)


@router.get("/processes/{id}/kpi", response_model=KPIResult)
def get_process_kpi(id: UUID, session: Database):
    return processes.get_process_kpi(session, id)


@router.post("/processes/{id}/analyses", status_code=202, response_model=AnalysisView, response_model_exclude_unset=True)
def start_analysis(id: UUID, session: Database, request: Request, background: BackgroundTasks,
                   payload: AnalysisInput | None = None):
    response = analyses.start_analysis(session, id)
    background.add_task(request.app.state.analysis_runner.run, response["id"], (payload or AnalysisInput()).goals)
    return response


@router.get("/analyses/{id}", response_model=AnalysisView, response_model_exclude_unset=True)
def get_analysis(id: UUID, session: Database):
    return analyses.get_analysis(session, id)


@router.get("/processes/{id}/scenarios", response_model=list[ScenarioSummary])
def list_scenarios(id: UUID, session: Database):
    session.get_process(id)
    return session.list_scenarios(id)


@router.get("/processes/{id}/analysis-signals", response_model=list[Problem] | None)
def get_source_signals(id: UUID, session: Database):
    return analyses.source_signals(session, id)


@router.post("/processes/{id}/scenarios", status_code=201, response_model=ScenarioView)
def create_scenario(id: UUID, session: Database, payload: Annotated[dict, Body()]):
    if "analysis_id" not in payload:
        return scenarios.create_official(session, id, payload)
    try:
        requested = AnalysisScenario.model_validate(payload)
    except ValidationError as error:
        raise RequestValidationError(error.errors()) from error
    return scenarios.create_from_analysis(
        session, id, requested.analysis_id, requested.name, requested.recommendation_ids,
    )


@router.get("/scenarios/{id}", response_model=ScenarioView)
def get_scenario(id: UUID, session: Database):
    return scenarios.get_scenario(session, id)


@router.patch("/scenarios/{id}", response_model=ScenarioView)
def update_scenario(id: UUID, session: Database, payload: ScenarioEdit, revision: Revision = None):
    return scenarios.update_scenario(session, id, payload.model_dump(mode="json", exclude_unset=True), revision)


@router.post("/scenarios/{id}/patches", response_model=ScenarioView)
def patch_scenario(id: UUID, session: Database, payload: GraphPatch, revision: Revision = None):
    operations = [operation.model_dump(mode="json", exclude_unset=True) for operation in payload.operations]
    return scenarios.patch_scenario(session, id, operations, revision)


@router.post("/scenarios/{id}/preview", response_model=ScenarioView)
def preview_scenario(id: UUID, session: Database, payload: ScenarioEdit, revision: Revision = None):
    return scenarios.preview_scenario(session, id, payload.model_dump(mode="json", exclude_unset=True), revision)


@router.get("/scenarios/{id}/kpi", response_model=KPIResult)
def get_scenario_kpi(id: UUID, session: Database):
    return scenarios.get_scenario_kpi(session, id)


@router.get("/scenarios/{id}/comparison", response_model=Comparison)
def get_comparison(id: UUID, session: Database):
    return scenarios.get_comparison(session, id)
