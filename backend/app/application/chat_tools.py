"""Scoped read and preview functions for a host-bound MCP adapter."""

from copy import deepcopy

from app.domain.entities.records import ScenarioSnapshot
from app.domain.services.graph_patch import merge_overrides
from app.domain.services.scenario import materialize
from app.domain.services.validation import DomainError
from app.schemas import ChatRequest, ChatStepUpdate


def find_step(steps: list[dict], step_id: str) -> dict:
    for step in steps:
        if step["step_id"] == step_id:
            return step
    raise DomainError("UNKNOWN_STEP", "Шаг отсутствует в текущем процессе.", [{"step_id": step_id}])


def get_step(context: ChatRequest, step_id: str) -> dict:
    as_is = find_step(context.source_data["steps"], step_id)
    to_be = find_step(context.scenario.steps, step_id) if context.scenario else None
    decision = next((item for item in context.scenario.step_decisions if item["step_id"] == step_id), None) \
        if context.scenario else None
    return deepcopy({"as_is": as_is, "to_be": to_be, "decision": decision})


def get_kpi(context: ChatRequest) -> dict:
    saved = context.scenario._saved if context.scenario else None
    comparison = materialize(context.source_data, saved.parameters, saved.applied_recommendations)["comparison"] \
        if saved else None
    return {"original_kpi": context.original_kpi.model_dump(), "comparison": comparison}


def get_recommendations(context: ChatRequest, step_id: str | None = None) -> dict:
    if step_id is not None:
        find_step(context.source_data["steps"], step_id)
    if context.analysis is None:
        return {"analysis_id": None, "problems": [], "recommendations": [],
                "no_improvement_reason": "Для процесса пока нет завершённого анализа."}
    data = context.analysis.model_dump(mode="json", exclude_none=True)
    if step_id is not None:
        data["problems"] = [problem for problem in data["problems"] if step_id in problem["step_ids"]]
        ids = {problem["id"] for problem in data["problems"]}
        data["recommendations"] = [
            item for item in data["recommendations"]
            if ids.intersection(item["problem_ids"])
            or any(op["step_id"] == step_id for op in item["proposed_changes"]["operations"])
        ]
    return {"analysis_id": str(context.analysis_id), **data}


def build_step_preview(source: dict, saved: ScenarioSnapshot, change: ChatStepUpdate) -> tuple[dict, dict]:
    if saved.type != "PARAMETRIC":
        raise DomainError("CHAT_SCENARIO_TYPE", "Чат поддерживает правки параметрического сценария.")
    original = find_step(source["steps"], change.step_id)
    if original["automation_policy"] == "manual_only":
        raise DomainError("MANUAL_TIME_FIXED", "Активное время ручного шага должно сохраняться.")
    old_view = materialize(source, saved.parameters, saved.applied_recommendations)
    before = find_step(old_view["graph"]["nodes"], change.step_id)["processing_min"]
    if before == change.processing_min:
        raise DomainError("CHAT_NO_CHANGE", "Активное время уже имеет указанное значение.")

    existing = saved.parameters["step_overrides"]
    override = next((item.copy() for item in existing if item["step_id"] == change.step_id), None)
    if override is None:
        decision = find_step(old_view["step_decisions"], change.step_id)
        override = {"step_id": change.step_id, "technology": decision["technology"], "rationale": decision["rationale"]}
    override.pop("processing_factor", None)
    override.update(processing_min=change.processing_min, processing_assumption=change.processing_assumption)
    params = saved.parameters | {"step_overrides": merge_overrides(existing, [override])}
    preserved = [item for item in saved.assumptions
                 if (item["step_id"], item["metric"]) != (change.step_id, "processing_min")]
    provenance = preserved + [{"step_id": change.step_id, "metric": "processing_min",
                               "explanation": change.processing_assumption, "origin": "user"}]
    view = materialize(source, params, saved.applied_recommendations, previous_assumptions=provenance)
    preview = {"step_id": change.step_id, "before": before, "after": change.processing_min,
               "comparison": view["comparison"], "assumption": change.processing_assumption}
    return preview, view


def preview_step_update(context: ChatRequest, step_id: str, processing_min: float, processing_assumption: str) -> dict:
    saved = context.scenario._saved if context.scenario else None
    if saved is None:
        raise DomainError("CHAT_SCENARIO_REQUIRED", "Для предпросмотра выберите сохранённый сценарий.", status=409)
    change = ChatStepUpdate(step_id=step_id, processing_min=processing_min, processing_assumption=processing_assumption)
    preview, _ = build_step_preview(context.source_data, saved, change)
    return preview
