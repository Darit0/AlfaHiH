"""Input-format evidence and workload signals shared by both analysis providers."""

import re
from dataclasses import dataclass
from decimal import Decimal

from app.schemas import Problem, Technology


ACTIVE_MIN = 5
WORKLOAD_REVIEW_HOURS = 160


@dataclass(frozen=True)
class DocumentEvidence:
    technology: Technology | None
    explanation: str


# A PDF may already contain searchable text. OCR needs evidence of an image source.
IMAGE_SOURCE = r"(?:скан\w*|скриншот\w*|фото(?:графи\w*)?|изображени\w*|scans?\b|scanned\b|images?\b)"
STRUCTURED_SOURCE = r"(?:структурирован\w*|таблиц\w*|api\b|json\b|csv\b|xlsx?\b|structured\b|spreadsheet\w*)"
CHECKLIST = r"(?:комплект\w*|полнот\w*|чек[- ]?лист\w*|checklist\b|completeness\b)"
NEGATED_VERB = r"не\s+(?:использ\w*|поступ\w*|приход\w*|обрабат\w*|требу\w*|нуж\w*|предостав\w*)"
NEGATION = rf"(?:без|нет|никаких|отсутств\w*|{NEGATED_VERB}|no|without)"
MISSING = rf"(?:отсутств\w*|нет\b|{NEGATED_VERB}|are\s+(?:absent|unavailable|not\s+used))"
SOURCE_OBJECT = r"(?:документ\w*|бланк\w*|заявлени\w*|форм\w*|documents?|forms?)"
UNCERTAIN = re.compile(r"\b(?:возможн[оаы]|возможен|при необходимости|неизвест\w*|неяс\w*|уточнить|possibly|unknown)\b|\?")
UNSTRUCTURED = re.compile(
    r"\b(?:не\s*структурирован\w*|unstructured)\b(?:\s+(?:таблиц\w*|spreadsheets?))?"
    r"|\bтаблиц\w*\s+не\s+структурирован\w*"
)


def source_status(text: str, source: str) -> str:
    # Qualifiers apply to mentions in the same statement, not to unrelated pilot risks.
    negative = rf"\b{NEGATION}\s+(?:\w+\s+)?{source}|\b{source}(?:\s+{SOURCE_OBJECT})?\s+{MISSING}"
    status = "absent"
    for statement in re.split(r"[.;!\n]+|(?<=\?)", text):
        affirmed = re.sub(negative, " ", statement)
        if re.search(rf"\b{source}", affirmed):
            if not UNCERTAIN.search(affirmed):
                return "present"
            status = "possible"
    return status


def document_evidence(description: str) -> DocumentEvidence:
    text = description.casefold()
    images = source_status(text, IMAGE_SOURCE)
    structured = source_status(UNSTRUCTURED.sub(" ", text), STRUCTURED_SOURCE)
    if "possible" in (images, structured) or images == structured == "present":
        return DocumentEvidence(None, "Уточните, какие поля вводятся из изображений, а какие уже доступны в электронном виде.")
    if images == "present":
        return DocumentEvidence(Technology.OCR_LLM_HUMAN_REVIEW, "В описании указан источник в виде сканов или изображений.")
    if structured == "present":
        return DocumentEvidence(Technology.RULES_API, "В описании указан структурированный источник полей.")
    if source_status(text, CHECKLIST) == "present":
        return DocumentEvidence(Technology.RULES_API, "В описании указана проверка комплектности документов.")
    return DocumentEvidence(None, "Уточните формат документа, источник полей и критерии проверки.")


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
            if step["action_type"] == "document_analysis":
                signal.description += " " + document_evidence(step.get("description", "")).explanation
    if minutes < ACTIVE_MIN and hours >= WORKLOAD_REVIEW_HOURS:
        signals.append(Problem(
            id=f"{step['step_id']}:monthly_workload", step_ids=[step["step_id"]],
            type="monthly_workload", severity="medium",
            evidence={**facts, "processing_min": minutes, "monthly_review_threshold_hours": WORKLOAD_REVIEW_HOURS},
            description=f"Короткий массовый шаг: {workload} Проверьте объём и трудозатраты. "
                        f"Время на заявку ниже порога автоматических рекомендаций ({ACTIVE_MIN} мин).",
        ))
