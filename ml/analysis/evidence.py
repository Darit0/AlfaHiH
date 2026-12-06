"""Input-format evidence and workload signals shared by both analysis providers."""

import re
from dataclasses import dataclass
from decimal import Decimal

from app.schemas import Problem


ACTIVE_MIN = 5
WORKLOAD_REVIEW_HOURS = 160


@dataclass(frozen=True)
class StepEvidence:
    option: str | None
    explanation: str


# A PDF may already contain searchable text. OCR needs evidence of an image source.
IMAGE_SOURCE = r"(?:скан\w*|скриншот\w*|фото(?:графи\w*)?|изображени\w*|scans?\b|scanned\b|images?\b)"
STRUCTURED_FIELDS = r"(?:структурирован\w*|таблиц\w*|json\b|csv\b|xlsx?\b|structured\b|spreadsheet\w*)"
API = r"api\b"
EXPORT = r"(?:выгруз\w*|экспорт\w*|exports?)"
CHECKLIST = r"(?:комплект\w*|полнот\w*|чек[- ]?лист\w*|checklist\b|completeness\b)"
FIXED_REPORT = (r"(?:шаблон\w*|только\s+(?:числ\w*|показател\w*)|"
                r"(?:фиксирован\w*|стандартн\w*|заданн\w*)\s+(?:\w+\s+){0,2}(?:пол[ея]\w*|форм\w*|таблиц\w*|отч[её]т\w*)|"
                r"fixed\s+(?:numeric\s+)?(?:fields?|format)|template\w*)")
COMMENT = r"(?:комментари\w*|пояснени\w*|commentary)"
NARRATIVE = (r"(?:(?:свободн\w+|вариативн\w+|авторск\w+)\s+текст\w*|"
             r"(?:свободн\w+|текстов\w+|авторск\w+)\s+комментари\w*|текст\w*\s+комментари\w*|"
             r"(?:пиш\w*|сочиня\w*|составля\w*|формулиру\w*|готовит)\s+(?:\w+\s+)?комментари\w*|"
             r"(?:текстов\w+\s+)?(?:объяснен\w*|пояснен\w*)\s+(?:причин\w*|отклонени\w*)|"
             r"narrative\w*|free[- ](?:form\s+)?text|commentary)")
CANNED_COMMENT = (r"(?:комментари\w*\s+(?:выбира\w*\s+)?из\s+справочник\w*|"
                 r"(?:готов\w*|типов\w*|заготовлен\w*)\s+комментари\w*)")
REPEATABLE = r"(?:повторя\w*|повторн\w*|регулярн\w*|однотипн\w*|кажд\w+\s+раз|repetit\w*|recurr\w*)"
STABLE_UI = (r"(?:(?:стабил\w*|устойчив\w*|неизменн\w*)\s+(?:\w+\s+)?(?:интерфейс\w*|экран\w*|форм\w*)|"
             r"(?:интерфейс\w*|экран\w*)\s+стабил\w*|stable\s+(?:ui|interface))")
FORMAL_RULE = r"(?:правил\w*|порог\w*|формул\w*|услови\w*\s+проверк\w*|rules?|formulas?|thresholds?)"
TEMPLATE_NOTICE = r"(?:шаблон\w*|типов\w*|однотип\w*|стандартиз\w*|templates?|standardized)"
NEGATED_VERB = (r"не\s+(?:использ\w*|поступ\w*|приход\w*|обрабат\w*|требу\w*|нуж\w*|"
                r"предостав\w*|предусмотр\w*|составля\w*|готов\w*|пиш\w*|вход\w*|добавля\w*|формиру\w*)")
NEGATION = rf"(?:без|нет|никаких|отсутств\w*|{NEGATED_VERB}|no|without)"
MISSING = rf"(?:отсутств\w*|недоступ\w*|нет\b|{NEGATED_VERB}|(?:is|are)\s+(?:absent|unavailable|not\s+used))"
SOURCE_OBJECT = r"(?:документ\w*|бланк\w*|заявлени\w*|форм\w*|documents?|forms?)"
UNCERTAIN = re.compile(r"\b(?:возможн[оаы]|возможен|при необходимости|неизвест\w*|неяс\w*|уточнить|"
                       r"планиру\w*|предлагается|если|после внедрения|в будущем|в перспективе|будет|будут|possibly|planned|unknown|if)\b|\?")
UNSTRUCTURED = re.compile(
    r"\b(?:не\s*структурирован\w*|unstructured)\b(?:\s+(?:таблиц\w*|spreadsheets?))?"
    r"|\bтаблиц\w*\s+не\s+структурирован\w*"
)


def source_status(text: str, source: str) -> str:
    """Distinguish explicit absence, hypothetical use and current evidence."""
    negative = rf"\b{NEGATION}\s+(?:\w+\s+)?{source}|\b{source}(?:\s+{SOURCE_OBJECT})?\s+{MISSING}"
    found = set()
    for statement in re.split(r"[.;!\n]+|(?<=\?)|,\s*(?:но|однако)\s+", text):
        hypothetical = UNCERTAIN.search(statement) is not None
        affirmed, count = re.subn(negative, " ", statement)
        if count:
            found.add("possible" if hypothetical else "absent")
        if re.search(rf"\b{source}", affirmed):
            found.add("possible" if hypothetical else "present")
    if len(found) > 1:
        return "possible"
    return next(iter(found), "unmentioned")


def step_evidence(step: dict) -> StepEvidence | None:
    """Prefer an explicit description, including its denials, over a short step title."""
    fields = [step.get("description", "").casefold(), step["name"].casefold()]

    def status(pattern: str) -> str:
        for field in fields:
            text = UNSTRUCTURED.sub(" ", field) if pattern == STRUCTURED_FIELDS else field
            value = source_status(text, pattern)
            if value != "unmentioned":
                return value
            if pattern == STRUCTURED_FIELDS and field != text:
                return "absent"
        return "unmentioned"

    kind = step["action_type"]
    if kind == "document_analysis":
        images = status(IMAGE_SOURCE)
        formats = (status(STRUCTURED_FIELDS), status(API))
        structured = next((value for value in ("present", "possible") if value in formats), "unmentioned")
        if "possible" in (images, structured) or images == structured == "present":
            return StepEvidence(None, "Уточните, какие поля вводятся из изображений, а какие уже доступны в электронном виде.")
        if images == "present":
            return StepEvidence("document_analysis", "В описании шага указан источник в виде сканов или изображений.")
        if structured == "present":
            return StepEvidence("rule_check", "В описании шага указан структурированный источник полей.")
        if status(CHECKLIST) == "present":
            return StepEvidence("rule_check", "В описании шага указана проверка комплектности документов.")
        return StepEvidence(None, "Уточните формат документа, источник полей и критерии проверки.")

    if kind == "reporting":
        fixed, narrative = status(FIXED_REPORT), status(NARRATIVE)
        comment = source_status(fields[0], COMMENT)
        if comment in {"absent", "possible"} and source_status(fields[0], NARRATIVE) == "unmentioned":
            narrative = comment
        if status(CANNED_COMMENT) == "present":
            fixed = "present"
        if fixed == "present" and narrative in {"unmentioned", "absent"}:
            return StepEvidence("report_template", "В отчёте используются заранее заданные поля или установленный шаблон.")
        if narrative == "present" and fixed in {"unmentioned", "absent"}:
            return StepEvidence("reporting", "В задачу входит подготовка текстового комментария или объяснения.")
        return StepEvidence(None, "Уточните, какие поля заполняются по шаблону и требуется ли авторское пояснение.")

    if kind in {"data_entry", "data_lookup"}:
        api = status(API)
        repeatable = status(REPEATABLE) == "present"
        if status(STRUCTURED_FIELDS) == "present" or api == "present":
            return StepEvidence(kind, "Указан структурированный источник полей. Проверьте доступ и соответствие полей.")
        if api == "absent":
            if repeatable and status(STABLE_UI) == "present":
                return StepEvidence("rpa", "Повторяются действия в стабильном интерфейсе, доступный API отсутствует.")
            return StepEvidence(None, "Уточните, можно ли получать выгрузку, насколько повторяемы действия и стабилен ли интерфейс.")
        if kind == "data_lookup" and repeatable and status(EXPORT) == "present" and api != "possible":
            return StepEvidence(kind, "Указана регулярная выгрузка. Проверьте формат, доступ к источнику и соответствие ключей.")
        return StepEvidence(None, "Уточните формат входных полей, повторяемость переноса и доступные интерфейсы.")

    if kind == "rule_check":
        if status(FORMAL_RULE) == "present" or status(CHECKLIST) == "present":
            return StepEvidence(kind, "В шаге указаны условия, формулы или перечень для сверки.")
        return StepEvidence(None, "Уточните, какие условия формализованы и какие исключения разбирает специалист.")

    if kind == "notification":
        if status(TEMPLATE_NOTICE) == "present":
            return StepEvidence(kind, "Указан повторяемый формат уведомления.")
        return StepEvidence(None, "Уточните, есть ли утверждённый шаблон и правила подстановки полей.")
    return None


def add_workload_evidence(step: dict, volume: int, signals: list[Problem]) -> None:
    minutes = step["processing_min"]
    hours = Decimal(str(minutes)) * Decimal(str(volume)) / 60
    facts = {"monthly_volume": volume, "monthly_labor_hours": float(hours)}
    hours_label = f"{hours:,.2f}".replace(",", " ").replace(".", ",")
    workload = f"{minutes:g} мин × {volume} заявок / 60 = {hours_label} ч/мес."
    for signal in signals:
        if signal.type == "active_time":
            signal.evidence.update(facts)
            signal.description += f" Нагрузка: {workload}"
            evidence = step_evidence(step)
            if evidence is not None:
                signal.description += " " + evidence.explanation
    if minutes < ACTIVE_MIN and hours >= WORKLOAD_REVIEW_HOURS:
        signals.append(Problem(
            id=f"{step['step_id']}:monthly_workload", step_ids=[step["step_id"]],
            type="monthly_workload", severity="medium",
            evidence={**facts, "processing_min": minutes, "monthly_review_threshold_hours": WORKLOAD_REVIEW_HOURS},
            description=f"Короткий массовый шаг: {workload} Проверьте объём и трудозатраты. "
                        f"Время на заявку ниже порога автоматических рекомендаций ({ACTIVE_MIN} мин).",
        ))
