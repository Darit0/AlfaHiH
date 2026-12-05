from collections.abc import Iterable
from uuid import uuid4

from app.domain.services.calculator import compare
from app.domain.services.graph_patch import apply_overrides, merge_overrides, overrides_from_operations
from app.domain.services.validation import DomainError, TO_BE_VALIDATOR, validate_schema


def official_parameters(source: dict, payload: dict) -> dict:
    validate_schema(payload, TO_BE_VALIDATOR, "TO_BE_SCHEMA")
    if payload["process_id"] != source["process_id"]:
        raise DomainError("PROCESS_ID_MISMATCH", "Сценарий относится к другому процессу.")
    return payload


def create_parameters(source: dict, name: str) -> dict:
    return {"scenario_id": str(uuid4()), "process_id": source["process_id"], "name": name, "step_overrides": []}


def edit_parameters(parameters: dict, changes: dict) -> dict:
    updated = dict(parameters)
    for field, reset, default in (
        ("step_overrides", "reset_overrides", []),
        ("comparison_context", "reset_context", {}),
    ):
        if changes.get(reset) and field in changes:
            raise DomainError("EDIT_CONFLICT", f"Сброс и обновление {field} несовместимы.")
        if changes.get(reset):
            updated[field] = default
        elif field in changes:
            updated[field] = changes[field]
    return updated


def materialize(source: dict, params: dict, recommendations: list[dict],
                *, previous_assumptions: Iterable[dict] = ()) -> dict:
    official_parameters(source, params)
    graph, decisions = apply_overrides(source, params["step_overrides"])
    comparison = compare(source, graph["nodes"], params.get("comparison_context", {}))
    ml_steps = {step_id for item in recommendations for step_id in item["step_ids"]}
    origins = {(item["step_id"], item["metric"], item["explanation"]): item["origin"] for item in previous_assumptions}
    assumptions = [
        {"step_id": override["step_id"], "metric": f"{metric}_min",
         "explanation": override[f"{metric}_assumption"],
         "origin": origins.get(
             (override["step_id"], f"{metric}_min", override[f"{metric}_assumption"]),
             "ml" if override["step_id"] in ml_steps else "user",
         )}
        for override in params["step_overrides"]
        for metric in ("processing", "waiting")
        if f"{metric}_assumption" in override
    ]
    return {
        "graph": graph, "parameters": params, "assumptions": assumptions,
        "applied_recommendations": recommendations, "comparison": comparison,
        "kpi": comparison["to_be"], "step_decisions": decisions,
    }


def proposal(source: dict, result: dict, selected: set[str] | None = None) -> tuple[dict, list[dict], list[dict]]:
    params = create_parameters(source, "Предварительный To-Be")
    overrides, accepted, rejected = [], [], []
    available = {item["id"] for item in result["recommendations"]}
    if selected is not None and selected - available:
        raise DomainError("UNKNOWN_RECOMMENDATION", "Выбрана неизвестная рекомендация.")
    for item in result["recommendations"]:
        if selected is not None and item["id"] not in selected:
            continue
        changes = overrides_from_operations(item["proposed_changes"]["operations"])
        changed_ids = {change["step_id"] for change in changes}
        try:
            if changed_ids.intersection(change["step_id"] for change in overrides):
                raise DomainError("PATCH_CONFLICT", "Для шага уже выбрано другое предложение.")
            candidate = merge_overrides(overrides, changes)
            materialize(source, params | {"step_overrides": candidate}, [])
        except DomainError as error:
            if selected is not None:
                raise
            rejected.append({"id": item["id"], "code": error.code, "message": error.message})
            continue
        if changed_ids:
            accepted.append({"id": item["id"], "step_ids": sorted(changed_ids)})
            overrides = candidate
    return params | {"step_overrides": overrides}, accepted, rejected


def retain_recommendations(recommendations: list[dict], changed_ids: set[str]) -> list[dict]:
    return [
        item | {"step_ids": unchanged}
        for item in recommendations
        if (unchanged := [step_id for step_id in item["step_ids"] if step_id not in changed_ids])
    ]
