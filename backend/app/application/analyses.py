from copy import deepcopy
from uuid import UUID

from app.application.storage import Storage
from app.domain.entities.records import AnalysisRecord, ProcessSnapshot
from app.domain.services.scenario import materialize, proposal
from app.domain.services.validation import ensure_finite
from app.schemas import AnalysisRequest, AnalysisResult


def analysis_view(job: AnalysisRecord) -> dict:
    payload = job.result or {}
    return {"id": job.id, "process_id": job.process_id, "status": job.status,
            "error_message": job.error_message, "result": payload.get("analysis"),
            "preview": payload.get("preview"), "rejected_recommendations": payload.get("rejected_recommendations", [])}


def start_analysis(storage: Storage, process_id: UUID) -> dict:
    storage.get_process(process_id)
    return analysis_view(storage.add_analysis(process_id))


def get_analysis(storage: Storage, id: UUID) -> dict:
    return analysis_view(storage.get_analysis(id))


def source_signals(storage: Storage, process_id: UUID) -> list[dict] | None:
    storage.get_process(process_id)
    job = storage.latest_completed_analysis(process_id)
    return job.result["analysis"]["problems"] if job is not None else None


def prepare_request(process: ProcessSnapshot, goals: list[str]) -> AnalysisRequest:
    return AnalysisRequest(
        source_data=deepcopy(process.source_data), graph=deepcopy(process.graph), kpi=process.kpi,
        constraints={
            "topology": "linear",
            "automation_policies": {step["step_id"]: step["automation_policy"] for step in process.source_data["steps"]},
            "time_unit": "minutes_per_case",
            "factors_relative_to": "as_is",
        },
        goals=goals,
    )


def validate_result_links(source: dict, result: dict) -> None:
    step_ids = {step["step_id"] for step in source["steps"]}
    problem_ids = set()
    for problem in result["problems"]:
        if problem["id"] in problem_ids or set(problem["step_ids"]) - step_ids:
            raise ValueError("Invalid problem identifier or step reference.")
        problem_ids.add(problem["id"])
    recommendation_ids = set()
    for recommendation in result["recommendations"]:
        if recommendation["id"] in recommendation_ids or set(recommendation["problem_ids"]) - problem_ids:
            raise ValueError("Invalid recommendation identifier or problem reference.")
        if any(assumption["step_id"] not in step_ids for assumption in recommendation["assumptions"]):
            raise ValueError("Invalid assumption step reference.")
        recommendation_ids.add(recommendation["id"])


def prepare_result(source: dict, output: AnalysisResult | dict) -> dict:
    result = AnalysisResult.model_validate(output).model_dump(mode="json", exclude_none=True)
    ensure_finite(result)
    validate_result_links(source, result)
    params, accepted, rejected = proposal(source, result)
    return {"analysis": result, "preview": materialize(source, params, accepted),
            "rejected_recommendations": rejected}
