"""Expert recommendations for the validated linear As-Is supplied by Backend."""

from dataclasses import dataclass
from typing import Any

from app.schemas import (
    AnalysisRequest, AnalysisResult, GraphPatch, PatchOperation, Problem, Recommendation, Technology,
)

ACTIVE_MIN = 5
ACTIVE_SHARE = 0.15
WAITING_MIN = 30
WAITING_SHARE = 0.15
ERROR_RATE = 0.05

CRITERIA = {
    "active_threshold_min": ACTIVE_MIN,
    "active_share_threshold": ACTIVE_SHARE,
    "waiting_threshold_min": WAITING_MIN,
    "waiting_share_threshold": WAITING_SHARE,
    "error_rate_threshold": ERROR_RATE,
    "method": "Для сигнала времени нужны оба порога: минуты на заявку и доля в сумме по своей категории. "
              "Доля цикла приводится для контекста. Нулевой итог даёт долю 0. Частота ошибок считается отдельно.",
    "ranking": "После проверки политики и допустимой операции сортируем по убыванию доли активного времени, "
               "применимости и качества основания, затем по возрастанию риска и позиции в исходной цепочке.",
    "scales": "Применимость: 2 — детерминированная задача, 1 — вероятностный помощник под контролем. "
              "Основание: 2 — в описании найден признак из справочника, 1 — есть только тип действия. "
              "Риск: 1 — сбой детерминированного правила или передачи, 2 — также смысловые ошибки модели. "
              "Это экспертный приоритет, вероятности и затраты внедрения не оцениваются.",
    "effect": "Рекомендации описывают пилот с исходными временами. Минуты и коэффициенты требуют замера "
              "и отдельного обоснования для работы и ожидания. KPI рассчитывает Backend.",
    "goals": "Пороги едины для всех целей. Объём и ставка относятся к масштабу процесса. "
             "Применимость оценивается по задаче и ограничениям.",
}


@dataclass(frozen=True)
class Pilot:
    technology: Technology
    markers: tuple[str, ...]
    prerequisite: str
    risk: str
    review_item: str
    measurement: str
    probabilistic: bool = False


PILOTS = {
    "data_entry": Pilot(
        Technology.RULES_API, ("структурир", "стандартн", "structured", "schema"),
        "Подтвердить структурированный источник, соответствие полей и доступ к API. "
        "Ручной ввод оставить для исключений; RPA рассматривать при отсутствии API и стабильном интерфейсе.",
        "Смена формата может записать значение в неверное поле.",
        "поля по первичному источнику",
        "Сравнить время ручного ввода с интеграцией, включая исправления и исключения.",
    ),
    "data_lookup": Pilot(
        Technology.RULES_API, ("регулярн", "выгруз", "повтор", "api", "recurr", "export"),
        "Проверить источники, соответствие ключей и доступ к API. "
        "Ручная выгрузка остаётся резервом; RPA требует устойчивого интерфейса и проверок полноты.",
        "Неполная или устаревшая выгрузка исказит результат.",
        "полноту, период и ключи выгрузки по источникам",
        "Сравнить время ручной и интеграционной выгрузки с проверкой полноты.",
    ),
    "rule_check": Pilot(
        Technology.RULES_API, ("фиксирован", "заданн", "детерминир", "fixed", "rule"),
        "Формализовать условия сверки и контрольные примеры. Передавать исключения сотруднику.",
        "Неполный набор правил пропустит часть расхождений.",
        "расхождения по контрольным примерам и актуальность правил",
        "Сопоставить результаты с ручной сверкой и замерить разбор исключений.",
    ),
    "document_analysis": Pilot(
        Technology.OCR_LLM_HUMAN_REVIEW, ("скан", "pdf", "извлеч", "scan", "extract"),
        "Проверить читаемость, формат и допустимость обработки. При наличии структурированных полей "
        "проверить обычный парсер и правила. Ручная сверка остаётся для каждого документа.",
        "Извлечение может пропустить документ, поле или исказить значение.",
        "извлечённые поля и комплектность по оригиналам",
        "Замерить извлечение и сверку на размеченных документах, включая время исправления ошибок.",
        probabilistic=True,
    ),
    "notification": Pilot(
        Technology.TEMPLATE_AUTOMATION, ("шаблон", "стандартиз", "однотип", "template", "standard"),
        "Подтвердить шаблон, правила подстановки, разрешённых адресатов и обработку сбоев. "
        "Нестандартные сообщения составлять вручную.",
        "Ошибочная подстановка может передать неверные сведения или выбрать неверного адресата.",
        "текст, подставленные поля и адресата",
        "Замерить подготовку и проверку типового сообщения с шаблоном и вручную.",
    ),
    "reporting": Pilot(
        Technology.LLM_ASSISTANT, ("текст", "комментар", "нарратив", "narrative", "comment", "draft"),
        "Для вариативного текста подать проверенные показатели для черновика. "
        "Для фиксированного формата проверить шаблон, экспертные выводы оставить аналитику.",
        "Черновик может исказить цифры или выдумать причины отклонений.",
        "цифры черновика по источникам и выводы по фактам",
        "Замерить подготовку и правку черновиков, сверить точность фактов с ручными отчётами.",
        probabilistic=True,
    ),
}
DOCUMENT_CHECKLIST = Pilot(
    Technology.RULES_API, ("комплект", "полнот", "checklist", "completeness"),
    "Если перечень обязательных документов формализован и типы документов уже известны, "
    "проверить наличие по чек-листу. Проверка содержания и итоговое решение остаются за сотрудником.",
    "Исключения и неверная маркировка могут дать ложный результат проверки комплектности.",
    "комплектность по оригиналам и содержание документов",
    "Отдельно замерить проверку наличия, сверку содержания и обработку исключений.",
)


def fraction(value: float, total: float) -> float:
    return value / total if total else 0.0


def diagnose(step: dict[str, Any], active_total: float, waiting_total: float) -> list[Problem]:
    active = step["processing_min"]
    waiting = step["waiting_min"]
    cycle_share = fraction(active + waiting, active_total + waiting_total)
    problems = []
    for kind, field, value, total, minutes_threshold, share_threshold, limitation in (
        ("active_time", "processing_min", active, active_total, ACTIVE_MIN, ACTIVE_SHARE,
         "Вклад показывает масштаб работы. Повторяемость и доступность автоматизации требуют проверки."),
        ("waiting_time", "waiting_min", waiting, waiting_total, WAITING_MIN, WAITING_SHARE,
         "Причина ожидания неизвестна. Соберите отметки поступления, начала работы и внешних зависимостей."),
    ):
        share = fraction(value, total)
        if value >= minutes_threshold and share >= share_threshold:
            problems.append(Problem(
                id=f"{step['step_id']}:{kind}", step_ids=[step["step_id"]], type=kind,
                severity="high" if share >= 0.5 else "medium",
                evidence={field: value, "total_min": total, "share": share, "cycle_share": cycle_share,
                          "threshold_min": minutes_threshold, "share_threshold": share_threshold,
                          "limitation": limitation},
                description=f"Диагностический сигнал: {value:g} мин на заявку, "
                            f"{share:.1%} от суммы по категории. {limitation}",
            ))
    error_rate = step.get("error_rate")
    if error_rate is not None and error_rate >= ERROR_RATE:
        limitation = "Частота относится к случаям на этом шаге. Для интерпретации нужны объём замера и причины."
        problems.append(Problem(
            id=f"{step['step_id']}:error_rate", step_ids=[step["step_id"]], type="error_rate", severity="medium",
            evidence={"error_rate": error_rate, "share": error_rate, "threshold": ERROR_RATE,
                      "cycle_share": cycle_share, "limitation": limitation},
            description=f"Диагностический сигнал: ошибки в {error_rate:.1%} случаев на шаге. {limitation}",
        ))
    return problems


Rank = tuple[float, int, int, int, int]


def recommend(step: dict[str, Any], active: Problem, position: int) -> tuple[Rank, Recommendation] | None:
    policy = step["automation_policy"]
    pilot = PILOTS.get(step["action_type"])
    if policy == "manual_only" or pilot is None or step["role"].strip().casefold() in {"сервис", "service"}:
        return None

    description = step.get("description", "").casefold()
    has_marker = any(term in description for term in pilot.markers)
    if not has_marker and step["action_type"] == "document_analysis":
        pilot = DOCUMENT_CHECKLIST
        has_marker = any(term in description for term in pilot.markers)
        if not has_marker:
            return None
    if pilot.probabilistic and not has_marker:
        return None

    applicability, risk = (1, 2) if pilot.probabilistic else (2, 1)
    basis = 2 if has_marker else 1
    share = active.evidence["share"]
    source = "описание содержит подходящий признак" if has_marker else "основание ограничено типом действия"
    reasoning = (
        f"Условный пилот для шага типа {step['action_type']}. "
        f"Доля работы {share:.1%}, применимость {applicability}, основание {basis} ({source}), риск {risk}. "
        f"{pilot.prerequisite} {pilot.measurement} Для сравнения используются исходные времена."
    )
    control = {}
    if policy == "human_review" or pilot.probabilistic:
        control["human_control"] = (
            f"Ответственный исполнитель шага сверяет {pilot.review_item}, "
            "исправляет расхождения и вручную подтверждает результат до передачи."
        )
    operation = PatchOperation(op="update_step", step_id=step["step_id"], technology=pilot.technology,
                               rationale=reasoning, **control)
    recommendation = Recommendation(
        id=f"{step['step_id']}:pilot", problem_ids=[active.id], technology=pilot.technology,
        reasoning=reasoning, risks=[pilot.risk], limitations=[pilot.prerequisite], assumptions=[],
        proposed_changes=GraphPatch(operations=[operation]), **control,
    )
    return (-share, -applicability, -basis, risk, position), recommendation


def analyze(request: AnalysisRequest) -> AnalysisResult:
    steps = request.source_data["steps"]
    active_total = sum(step["processing_min"] for step in steps)
    waiting_total = sum(step["waiting_min"] for step in steps)
    problems: list[Problem] = []
    candidates: list[tuple[Rank, Recommendation]] = []
    for position, step in enumerate(steps):
        signals = diagnose(step, active_total, waiting_total)
        problems.extend(signals)
        active = next((signal for signal in signals if signal.type == "active_time"), None)
        if active is not None and "update_step" in request.allowed_operations:
            candidate = recommend(step, active, position)
            if candidate is not None:
                candidates.append(candidate)

    reason = None
    if not candidates:
        if "update_step" not in request.allowed_operations:
            reason = "Изменение параметров шагов отсутствует среди разрешённых операций."
        elif problems:
            reason = ("Для обоснованного пилота нужны уточнения о повторяемости работы, доступных данных "
                      "и причинах наблюдаемых задержек или ошибок.")
        else:
            reason = "Времена и доступные частоты ошибок не пересекают пороги для существенных сигналов."
    ordered = [item for _, item in sorted(candidates, key=lambda pair: pair[0])]
    return AnalysisResult(problems=problems, recommendations=ordered, no_improvement_reason=reason, criteria=CRITERIA)
