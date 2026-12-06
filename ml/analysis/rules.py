"""Deterministic process analysis based on disclosed thresholds and step context."""

from dataclasses import dataclass
from typing import Any

from app.schemas import (
    AnalysisRequest,
    AnalysisResult,
    Assumption,
    GraphPatch,
    PatchOperation,
    Problem,
    Recommendation,
    Technology,
)
from ml.analysis.evidence import ACTIVE_MIN, WORKLOAD_REVIEW_HOURS, add_workload_evidence, document_evidence

ACTIVE_THRESHOLD_MIN = ACTIVE_MIN
WAITING_THRESHOLD_MIN = 30
WAITING_TO_ACTIVE_RATIO = 2
ERROR_THRESHOLD = 0.05
PILOT_PROCESSING_FACTOR = 0.9
PILOT_WAITING_FACTOR = 0.9

CRITERIA = {
    "monthly_review_threshold_hours": WORKLOAD_REVIEW_HOURS,
    "active_threshold_min": ACTIVE_THRESHOLD_MIN,
    "waiting_threshold_min": WAITING_THRESHOLD_MIN,
    "waiting_to_active_ratio": WAITING_TO_ACTIVE_RATIO,
    "error_rate_threshold": ERROR_THRESHOLD,
    "processing_factor_for_pilot": PILOT_PROCESSING_FACTOR,
    "waiting_factor_for_pilot": PILOT_WAITING_FACTOR,
    "method": "Независимые сигналы для каждого шага. Сигнал ожидания требует выполнения обоих порогов.",
    "effect": "Коэффициенты задают гипотезу для пилота. Эффект проверяется замерами после внедрения.",
    "goals": "Цели передаются модулю. Версия на основе правил применяет одинаковые пороги.",
}


@dataclass(frozen=True)
class Option:
    technology: Technology
    reasoning: str
    processing_assumption: str
    limitation: str
    risk: str
    review_item: str


OPTIONS = {
    "data_entry": Option(
        Technology.RULES_API,
        "Если поля поступают в структурированном виде, интеграция может перенести их по фиксированным правилам.",
        "Гипотеза для пилота: автоматическое заполнение полей уменьшит ручной ввод. Замерить ввод и исправления.",
        "Нужны согласованные поля, форматы и доступ к API.",
        "Изменение формата источника может привести к неверному заполнению полей.",
        "заполненные поля с первичным источником",
    ),
    "data_lookup": Option(
        Technology.RULES_API,
        "Повторяемые выгрузки можно получать через API при наличии стабильных источников и прав доступа.",
        "Гипотеза для пилота: получение данных по API уменьшит время ручной выгрузки и переноса.",
        "Нужно проверить наличие интерфейсов, совместимость ключей и доступность источников.",
        "Неполная выгрузка или несогласованные версии данных исказят результат.",
        "полноту и даты выгрузки по источникам",
    ),
    "rule_check": Option(
        Technology.RULES_API,
        "Фиксированные условия сверки можно выразить детерминированными правилами и выделить исключения.",
        "Гипотеза для пилота: ручная сверка останется для исключений, подготовку результатов выполнят правила.",
        "Требуется формализовать правила и контрольные примеры.",
        "Неполные правила могут пропустить расхождение.",
        "отмеченные расхождения и актуальность правил",
    ),
    "document_analysis": Option(
        Technology.OCR_LLM_HUMAN_REVIEW,
        "OCR и извлечение данных могут подготовить поля документа для проверки сотрудником.",
        "Гипотеза для пилота: меньше ручного переноса полей при сохранении сверки каждого результата.",
        "Пилот зависит от качества документов и доступности эталона для оценки извлечения.",
        "Извлечение может пропустить поля или исказить значения.",
        "извлечённые поля и комплектность по исходным документам",
    ),
    "reporting": Option(
        Technology.LLM_ASSISTANT,
        "Помощник может подготовить черновик комментариев к уже рассчитанным показателям.",
        "Гипотеза для пилота: черновик сокращает время написания комментария при сохранении проверки цифр и смысла.",
        "Нужны подтверждённые цифры и примеры приемлемых комментариев.",
        "Черновик может придумать причину отклонения или неверно пересказать цифры.",
        "цифры черновика по источникам и выводы по фактам",
    ),
    "notification": Option(
        Technology.TEMPLATE_AUTOMATION,
        "Для повторяемого уведомления можно использовать согласованный шаблон и подстановку полей.",
        "Гипотеза для пилота: шаблон снижает время подготовки однотипного сообщения.",
        "Нужны шаблоны, проверенные адресаты и обработка ошибок отправки.",
        "Неверная подстановка может передать сообщение некорректному получателю.",
        "адресата и заполненные поля уведомления",
    ),
}


def get_signals(step: dict[str, Any], volume: int) -> list[Problem]:
    processing = step["processing_min"]
    waiting = step["waiting_min"]
    error_rate = step.get("error_rate")
    checks = [
        (
            processing >= ACTIVE_THRESHOLD_MIN,
            "active_time",
            "medium",
            {"processing_min": processing, "threshold_min": ACTIVE_THRESHOLD_MIN},
            f"Активная работа занимает {processing:g} мин на экземпляр. Участок стоит проверить на повторяемость.",
        ),
        (
            waiting >= WAITING_THRESHOLD_MIN and waiting >= processing * WAITING_TO_ACTIVE_RATIO,
            "waiting_time",
            "high",
            {
                "waiting_min": waiting,
                "processing_min": processing,
                "threshold_min": WAITING_THRESHOLD_MIN,
                "waiting_to_active_ratio_threshold": WAITING_TO_ACTIVE_RATIO,
            },
            f"Ожидание {waiting:g} мин при активной работе {processing:g} мин. Источник задержки нужно выяснить.",
        ),
    ]
    if error_rate is not None:
        checks.append(
            (
                error_rate >= ERROR_THRESHOLD,
                "error_rate",
                "medium",
                {"error_rate": error_rate, "threshold": ERROR_THRESHOLD},
                f"Частота ошибок {error_rate:.1%}. Перед изменением нужно уточнить типы и причины ошибок.",
            )
        )
    problems = [
        Problem(
            id=f"{step['step_id']}:{signal_type}",
            step_ids=[step["step_id"]],
            type=signal_type,
            severity=severity,
            evidence=evidence,
            description=description,
        )
        for triggered, signal_type, severity, evidence, description in checks
        if triggered
    ]
    add_workload_evidence(step, volume, problems)
    return problems


def select_option(step: dict[str, Any], signals: dict[str, Problem]) -> Option | None:
    if (
        "active_time" not in signals
        or step["automation_policy"] == "manual_only"
        or step["role"].strip().casefold() in {"сервис", "service"}
    ):
        return None
    if step["action_type"] == "document_analysis":
        evidence = document_evidence(step.get("description", ""))
        if evidence.technology == Technology.RULES_API:
            return OPTIONS["rule_check"]
        if evidence.technology is None:
            return None
    if step["action_type"] == "reporting":
        context = f"{step['name']} {step.get('description', '')}".casefold()
        if not any(term in context for term in ("текст", "комментар", "comment", "narrative")):
            return None
    return OPTIONS.get(step["action_type"])


def suggest(step: dict[str, Any], problems: list[Problem]) -> Recommendation | None:
    signals = {problem.type: problem for problem in problems}
    option = select_option(step, signals)
    queue_hypothesis = "waiting_time" in signals
    if option is None and not queue_hypothesis:
        return None

    rationale: list[str] = []
    limitations: list[str] = []
    risks: list[str] = []
    assumptions: list[Assumption] = []
    changes: dict[str, Any] = {}
    addressed: list[str] = []
    step_id = step["step_id"]
    human_control = None
    technology = Technology.NONE

    if option is not None:
        technology = option.technology
        active = signals["active_time"].evidence
        rationale.append(f"Шаг занимает {active['processing_min']:g} мин на заявку "
                         f"при объёме {active['monthly_volume']:g} в месяц.")
        if step["action_type"] == "document_analysis":
            rationale.append(document_evidence(step.get("description", "")).explanation)
        rationale.append(option.reasoning)
        addressed.append(signals["active_time"].id)
        limitations.append(option.limitation)
        risks.append(option.risk)
        changes.update(
            processing_factor=PILOT_PROCESSING_FACTOR,
            processing_assumption=option.processing_assumption,
        )
        assumptions.append(
            Assumption(step_id=step_id, metric="processing_min", explanation=option.processing_assumption)
        )
        if step["automation_policy"] == "human_review" or technology in {
            Technology.LLM_ASSISTANT,
            Technology.OCR_LLM_HUMAN_REVIEW,
        }:
            human_control = (
                f"Исполнитель ({step['role']}) проверяет {option.review_item}, "
                "исправляет расхождения и вручную подтверждает результат до передачи на следующий этап."
            )
    elif step["automation_policy"] == "manual_only":
        technology = Technology.MANUAL
        rationale.append("Выполнение и итоговое решение остаются за человеком. Активная работа сохраняется.")

    if queue_hypothesis:
        waiting_assumption = (
            "Организационная гипотеза: если ожидание связано с очередью к исполнителю, "
            "выделенные окна разбора очереди могут сократить задержку. Проверить по отметкам поступления и начала работы."
        )
        rationale.append("Выяснить причину задержки и при подтверждении очереди проверить расписание её разбора.")
        addressed.append(signals["waiting_time"].id)
        limitations.append("Источник ожидания не измерен. Нужны данные о поступлении и начале работы.")
        risks.append("Новые окна могут перенести задержку на другие задачи исполнителя.")
        changes.update(waiting_factor=PILOT_WAITING_FACTOR, waiting_assumption=waiting_assumption)
        assumptions.append(Assumption(step_id=step_id, metric="waiting_min", explanation=waiting_assumption))

    reasoning = " ".join(rationale)
    operation = PatchOperation(
        op="update_step",
        step_id=step_id,
        technology=technology,
        rationale=reasoning,
        **({"human_control": human_control} if human_control else {}),
        **changes,
    )
    return Recommendation(
        id=f"{step_id}:proposal",
        problem_ids=addressed,
        technology=technology,
        reasoning=reasoning,
        risks=risks,
        limitations=limitations,
        assumptions=assumptions,
        human_control=human_control,
        proposed_changes=GraphPatch(operations=[operation]),
    )


def analyze(request: AnalysisRequest) -> AnalysisResult:
    """Return candidate changes from the original process. The backend owns state and KPI."""
    steps = request.source_data["steps"]
    problems: list[Problem] = []
    recommendations: list[Recommendation] = []
    for step in steps:
        signals = get_signals(step, request.source_data["monthly_volume"])
        problems.extend(signals)
        if "update_step" in request.allowed_operations:
            proposal = suggest(step, signals)
            if proposal is not None:
                recommendations.append(proposal)

    no_improvement_reason = None
    if not recommendations:
        if not problems:
            max_processing = max(step["processing_min"] for step in steps)
            max_waiting = max(step["waiting_min"] for step in steps)
            error_rates = [step["error_rate"] for step in steps if "error_rate" in step]
            observed_errors = (
                f"Максимальная указанная частота ошибок {max(error_rates):.1%}."
                if error_rates
                else "Частота ошибок в источнике отсутствует."
            )
            no_improvement_reason = (
                f"Максимум активной работы {max_processing:g} мин, максимум ожидания {max_waiting:g} мин. "
                f"{observed_errors} По опубликованным порогам оснований менять параметры нет."
            )
        elif "update_step" not in request.allowed_operations:
            no_improvement_reason = "Изменение параметров шагов отсутствует среди разрешённых операций."
        else:
            no_improvement_reason = (
                "Есть диагностические сигналы. Для обоснованного изменения недостаточно данных "
                "о причинах ошибок, исполняемых действиях или доступной технологии."
            )

    return AnalysisResult(
        problems=problems,
        recommendations=recommendations,
        no_improvement_reason=no_improvement_reason,
        criteria=CRITERIA,
    )
