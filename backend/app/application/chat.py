from uuid import UUID

from app.application.storage import Storage
from app.domain.entities.records import AnalysisRecord
from app.domain.services.scenario import materialize
from app.domain.services.validation import DomainError
from app.schemas import ChatMessage, ChatRequest, ChatScenario


def select_analysis(storage: Storage, process_id: UUID, analysis_id: UUID | None,
                    linked_analysis_id: UUID | None) -> AnalysisRecord | None:
    if analysis_id is not None:
        analysis = storage.get_analysis(analysis_id)
        if analysis.process_id != process_id:
            raise DomainError("ANALYSIS_PROCESS_MISMATCH", "Анализ относится к другому процессу.")
        if analysis.status != "COMPLETED":
            raise DomainError("ANALYSIS_NOT_READY", "Анализ недоступен для чата.", status=409)
        return analysis
    if linked_analysis_id is not None:
        linked = storage.get_analysis(linked_analysis_id)
        if linked.process_id != process_id:
            raise DomainError("ANALYSIS_PROCESS_MISMATCH", "Анализ относится к другому процессу.")
        if linked.status == "COMPLETED":
            return linked
    return storage.latest_completed_analysis(process_id)


def prepare_chat(storage: Storage, process_id: UUID, scenario_id: UUID | None, analysis_id: UUID | None,
                 message: str, history: list[ChatMessage], supports_proposals: bool = False) -> ChatRequest:
    process = storage.get_process(process_id)
    scenario = None
    linked_analysis_id = None
    if scenario_id is not None:
        saved = storage.get_scenario(scenario_id)
        if saved.process_id != process_id:
            raise DomainError("SCENARIO_PROCESS_MISMATCH", "Сценарий относится к другому процессу.")
        linked_analysis_id = saved.analysis_id
        view = materialize(process.source_data, saved.parameters, saved.applied_recommendations,
                           previous_assumptions=saved.assumptions)
        comparison = view["comparison"]
        scenario = ChatScenario(
            id=saved.id, name=saved.name, steps=view["graph"]["nodes"],
            comparison_context=comparison["effective_context"],
            as_is_kpi=comparison["as_is"], to_be_kpi=comparison["to_be"],
            delta=comparison["delta"], step_decisions=view["step_decisions"], assumptions=view["assumptions"],
        )
        scenario._saved = saved
    analysis = select_analysis(storage, process_id, analysis_id, linked_analysis_id)
    return ChatRequest(
        process_id=process.id, source_data=process.source_data, original_kpi=process.kpi,
        scenario=scenario, analysis_id=analysis.id if analysis else None,
        analysis=analysis.result["analysis"] if analysis else None, message=message, history=history,
        supports_proposals=supports_proposals,
    )
