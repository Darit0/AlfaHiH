from datetime import timezone
from uuid import UUID

from app.application.storage import Storage
from app.domain.entities.records import ScenarioSnapshot
from app.domain.services.graph_patch import merge_overrides, overrides_from_operations
from app.domain.services.scenario import (
    edit_parameters, materialize, official_parameters, proposal, retain_recommendations,
)
from app.domain.services.validation import DomainError


def scenario_revision(scenario: ScenarioSnapshot) -> str:
    return scenario.updated_at.astimezone(timezone.utc).isoformat(timespec="microseconds")


def check_revision(scenario: ScenarioSnapshot, expected: str | None) -> None:
    if expected is not None and expected != scenario_revision(scenario):
        raise DomainError("SCENARIO_STALE", "Сохранённый сценарий изменился. Загрузите актуальные данные и проверьте черновик.", status=409)


def scenario_view(scenario: ScenarioSnapshot, view: dict) -> dict:
    return {"id": scenario.id, "process_id": scenario.process_id, "analysis_id": scenario.analysis_id,
            "name": scenario.name, "type": scenario.type, "revision": scenario_revision(scenario)} | view


def create_official(storage: Storage, id: UUID, payload: dict) -> dict:
    source = storage.get_process(id).source_data
    view = materialize(source, official_parameters(source, payload), [])
    return scenario_view(storage.add_scenario(id, None, view), view)


def create_from_analysis(storage: Storage, id: UUID, analysis_id: UUID, name: str,
                         recommendation_ids: list[str] | None) -> dict:
    source = storage.get_process(id).source_data
    job = storage.get_analysis(analysis_id)
    if job.process_id != id:
        raise DomainError("ANALYSIS_PROCESS_MISMATCH", "Анализ относится к другому процессу.")
    if job.status != "COMPLETED":
        raise DomainError("ANALYSIS_NOT_READY", "Анализ ещё не готов.", status=409)
    selected = set(recommendation_ids) if recommendation_ids is not None else None
    params, accepted, _ = proposal(source, job.result["analysis"], selected)
    params["name"] = name
    view = materialize(source, params, accepted)
    return scenario_view(storage.add_scenario(id, analysis_id, view), view)


def current_scenario(storage: Storage, id: UUID, *, lock: bool = False) -> tuple[ScenarioSnapshot, dict]:
    scenario = storage.get_scenario(id, lock=lock)
    return scenario, storage.get_process(scenario.process_id).source_data


def edited_scenario(scenario: ScenarioSnapshot, source: dict, changes: dict) -> dict:
    params = edit_parameters(scenario.parameters, changes)
    previous = scenario.applied_recommendations
    changed_ids = set()
    if isinstance(params["step_overrides"], list) and (
        "step_overrides" in changes or changes.get("reset_overrides")
    ):
        before = {item["step_id"]: item for item in scenario.parameters["step_overrides"]}
        after = {item["step_id"]: item for item in params["step_overrides"] or []}
        changed_ids = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
        previous = retain_recommendations(previous, changed_ids)
    assumptions = [item for item in scenario.assumptions if item["step_id"] not in changed_ids]
    return materialize(source, params, previous, previous_assumptions=assumptions)


def get_scenario(storage: Storage, id: UUID) -> dict:
    scenario, source = current_scenario(storage, id)
    view = materialize(source, scenario.parameters, scenario.applied_recommendations,
                       previous_assumptions=scenario.assumptions)
    return scenario_view(scenario, view)


def update_scenario(storage: Storage, id: UUID, changes: dict, revision: str | None = None) -> dict:
    scenario, source = current_scenario(storage, id, lock=True)
    check_revision(scenario, revision)
    view = edited_scenario(scenario, source, changes)
    return scenario_view(storage.update_scenario(id, view), view)


def patch_scenario(storage: Storage, id: UUID, operations: list[dict], revision: str | None = None) -> dict:
    scenario, source = current_scenario(storage, id, lock=True)
    check_revision(scenario, revision)
    changes = overrides_from_operations(operations)
    overrides = merge_overrides(scenario.parameters["step_overrides"], changes)
    params = scenario.parameters | {"step_overrides": overrides}
    changed_ids = {item["step_id"] for item in changes}
    previous = retain_recommendations(scenario.applied_recommendations, changed_ids)
    assumptions = [item for item in scenario.assumptions if item["step_id"] not in changed_ids]
    view = materialize(source, params, previous, previous_assumptions=assumptions)
    return scenario_view(storage.update_scenario(id, view), view)


def preview_scenario(storage: Storage, id: UUID, changes: dict, revision: str | None = None) -> dict:
    scenario, source = current_scenario(storage, id)
    check_revision(scenario, revision)
    return scenario_view(scenario, edited_scenario(scenario, source, changes))


def get_scenario_kpi(storage: Storage, id: UUID) -> dict:
    return storage.get_scenario(id).kpi


def get_comparison(storage: Storage, id: UUID) -> dict:
    scenario, source = current_scenario(storage, id)
    return materialize(source, scenario.parameters, scenario.applied_recommendations)["comparison"]
