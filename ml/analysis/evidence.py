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
    reviewer: str | None = None


# A PDF may already contain searchable text. OCR needs evidence of an image source.
SCAN_SOURCE = r"(?:скан(?:ы|а|ов|ам|ами|ах|ом)?\b|сканир\w*|scans?\b|scanned\b)"
IMAGE_SOURCE = (r"(?:скриншот\w*|фото\b|фотографи(?:я|и|й|ю|ей|ям|ях|ями)\b|фотосним\w*|фотокопи\w*|изображени\w*|"
                r"сним(?:ок|к\w*)\s+(?:бланк\w*|документ\w*|оригинал\w*|страниц\w*)|"
                r"images?\b|photos?\b|photographs?\b|(?:jpe?g|png|heic|heif|tiff?|webp)\b)")
IMAGE_FORMAT = rf"(?:{SCAN_SOURCE}|{IMAGE_SOURCE})"
IMAGE_REJECTION = re.compile(
    rf"\bотказ\w*\s+от\s+(?:\w+\s+)?{IMAGE_FORMAT}(?:\s+(?:и|или)\s+(?:\w+\s+)?{IMAGE_FORMAT})*|"
    rf"\b{IMAGE_FORMAT}\s+(?:\w+\s+){{0,3}}(?:остал\w*|сохранен\w*|храня\w*)\s+(?:только\s+)?"
    r"в\s+архив\w*\s+(?:закрыт\w*|бывш\w*|выведен\w*)"
)
STRUCTURED_FIELDS = (r"(?:структурирован\w*|таблиц\w*|(?:json|xml|csv|xlsx?)\b|"
                     r"(?:отдельн\w*|именован\w*|типизирован\w*)\s+пол[еяй]\w*|structured\b|spreadsheet\w*)")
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
                r"предостав\w*|предусмотр\w*|составля\w*|готов\w*|пиш\w*|вход\w*|добавля\w*|формиру\w*|"
                r"собран\w*|собира\w*|доступ\w*|размеч\w*|подтверж\w*|выбира\w*|классифицир\w*|"
                r"присваива\w*|распределя\w*|выполня\w*|провод\w*|принима\w*|выдел\w*)")
NEGATION = rf"(?:без|нет|ни|никаких|отсутств\w*|{NEGATED_VERB}|no|without)"
MISSING = (rf"(?:отсутств\w*|недоступ\w*|исключ[её]н\w*|запрещ[её]н\w*|нет\b|{NEGATED_VERB}|"
           rf"(?:is|are)\s+(?:absent|unavailable|not\s+used))")
SOURCE_OBJECT = (r"(?:документ\w*|бланк\w*|заявлени\w*|оригинал\w*|форм\w*|источник\w*|"
                 r"пол[еяй]\w*|вход\w*|данн\w*|выгруз\w*|архив\w*|истори\w*|пример\w*|"
                 r"documents?|forms?|sources?|records?|examples?)")
UNCERTAIN = re.compile(r"\b(?:возможн[оаы]|возможен|при необходимости|неизвест\w*|неяс\w*|уточнить|могут|"
                       r"планиру\w*|предлага\w*|предложен\w*|рассматрива\w*|предполага\w*|можно ли|если|после внедрения|"
                       r"в будущем|в перспективе|будет|будут|possibly|planned|unknown|if)\b|\?")
UNSTRUCTURED = re.compile(
    r"\b(?:не\s*структурирован\w*|unstructured)\b(?:\s+(?:таблиц\w*|spreadsheets?))?"
    r"|\bтаблиц\w*\s+не\s+структурирован\w*"
)
FREE_TEXT = (r"(?:(?:свободн\w*|произвольн\w*|неструктурирован\w*)\s+(?:текст\w*|форм\w*|описани\w*|сообщени\w*)|"
             r"своими словами|free[- ](?:form\s+)?text|unstructured (?:text|messages?))")
CATEGORY = r"(?:категори\w*|рубри\w*|класс\w*|тематическ\w*\s+(?:метк\w*|групп\w*|тем\w*|индекс\w*)|тем[аеуы]\b)"
AFFIRMED_WORD = r"(?!(?:не|никто|без)\b)\w+\s+"
CLASSIFY = (rf"(?:классификаци\w*|классифицир\w*|"
            rf"(?:выбира\w*|выбра\w*|определя\w*|назнача\w*|присваива\w*|проставля\w*|относи\w*|"
            rf"распределя\w*|разнос\w*|разбира\w*|группиру\w*)\s+(?:{AFFIRMED_WORD}){{0,5}}{CATEGORY}|"
            rf"{CATEGORY}\s+(?:{AFFIRMED_WORD}){{0,3}}(?:выбира\w*|определя\w*|назнача\w*|присваива\w*)|"
            r"(?:select|assign|predict|choose)\s+(?:\w+\s+){0,4}(?:category|label|class)\b|"
            r"classif(?:y|ies|ication)\b)")
CODE_MAPPING = (r"(?:(?:фиксирован\w*|заданн\w*|однозначн\w*)\s+(?:\w+\s+){0,3}"
                r"(?:сопоставлен\w*|соответств\w*|справочник\w*|карт\w*|кодов\w*)|"
                r"таблиц\w*\s+соответств\w*|кажд\w+\s+код\w*\s+соответству\w*|"
                r"(?:по|из)\s+(?:\w+\s+){0,2}(?:коду\b|кодам\b|справочник\w*)|"
                r"(?:category|label)\s+(?:is\s+)?(?:derived|mapped)\s+from\s+(?:a\s+)?code\b)")
CODE_INPUT = r"(?:код(?:а|у|е|ом|ы|ов|ам|ами|ах)?|codes?)\b"
CODE_ROUTING = (rf"(?:код\w*\s+(?:{AFFIRMED_WORD}){{0,5}}(?:маршрут\w*|направлени\w*|очеред\w*)|"
                rf"(?:маршрут\w*|направлени\w*|очеред\w*)\s+(?:{AFFIRMED_WORD}){{0,5}}код\w*)")
LABELED_HISTORY = (r"(?:размечен\w*\s+(?:\w+\s+){0,2}(?:истори\w*|архив\w*|пример\w*|обращени\w*|выборк\w*)|"
                   r"(?:истори\w*|архив\w*|выборк\w*|пример\w*)\s+(?:\w+\s+){0,3}размечен\w*|"
                   r"(?:подтвержд[её]нн\w*|проверенн\w*)\s+(?:\w+\s+)?метк\w*|"
                   r"(?:labeled|labelled)\s+(?:history|data|examples|dataset))")
LABEL_COVERAGE = (r"(?:(?:достаточн\w*|репрезентативн\w*|представительн\w*)\s+(?:\w+\s+){0,2}"
                  r"(?:выборк\w*|пример\w*|истори\w*|архив\w*|данн\w*)|"
                  r"покрыва\w*\s+(?:\w+\s+){0,2}(?:все|кажд\w+)\s+(?:\w+\s+)?(?:категори\w*|класс\w*|рубри\w*)|"
                  r"representative\s+(?:history|dataset|examples))")
PER_CLASS = (r"(?:по|для)\s+кажд\w+\s+(?:категори\w*|класс\w*|рубри\w*)\s+"
             r"(?:(?:есть|по|не менее|как минимум|от)\s+)?")
EXAMPLE_UNIT = r"(?:случа\w*|запис\w*|пример\w*)"
CLASS_COUNTS = rf"{PER_CLASS}\d[\d \u00a0\u202f]*\s+{EXAMPLE_UNIT}"
ZERO_OR_ONE = r"(?:[01]|ноль|один|одна|одному|одной|единственн\w*)"
UNSPLITTABLE_CLASS = (rf"(?:{PER_CLASS}(?:(?:всего|только)\s+)?{ZERO_OR_ONE}\s+{EXAMPLE_UNIT}|"
                      rf"{ZERO_OR_ONE}\s+{EXAMPLE_UNIT}\s+на\s+(?:кажд\w+\s+)?(?:класс|категорию|рубрику)\b)")
HOLDOUT = r"(?:отложенн\w*\s+выборк\w*|hold[- ]?out\s+(?:set|sample))"
READY = r"(?:выделен\w*|собран\w*|подготовлен\w*|сформирован\w*|доступн\w*|готова|не\s?пуст\w*|есть|available|ready)"
HOLDOUT_SIZE = rf"(?:(?:содержит|включает)\s+)?[1-9]\d*(?:[ \u00a0\u202f]\d{{3}})*\s+{EXAMPLE_UNIT}"
READY_HOLDOUT = (rf"(?:{HOLDOUT}\s+(?:уже\s+|is\s+)?{READY}|{READY}\s+(?:отдельн\w*\s+)?{HOLDOUT}|"
                 rf"{HOLDOUT}\s*[:—-]?\s*{HOLDOUT_SIZE})")
EMPTY = rf"(?:пуст\w*|(?:содержит\s+|включает\s+)?(?:0|ноль)\s+{EXAMPLE_UNIT}|empty|0\s+(?:records|examples))"
EMPTY_HOLDOUT = re.compile(rf"\b(?:{EMPTY}\s+{HOLDOUT}|{HOLDOUT}\s*[,:\-—]?\s*"
                           rf"(?:(?:уже\s+)?{READY},\s*(?:но\s+)?)?(?:в\s+ней\s+)?(?:пока\s+|is\s+)?{EMPTY})")
SENIOR = r"старш\w+\s+специалист\w*"
REVIEW = r"(?:проверя\w*|перепроверя\w*|подтвержда\w*|сверя\w*)"
SENIOR_REVIEW = rf"(?:{SENIOR}\s+{REVIEW}|{REVIEW}\s+{SENIOR})"


def source_status(text: str, source: str) -> str:
    """Distinguish explicit absence, hypothetical use and current evidence."""
    negative = (rf"\b(?:{NEGATION}|не)\s+(?:\w+\s+)?{source}|"
                rf"\b{source}(?:\s+{SOURCE_OBJECT}){{0,2}}\s+(?:пока\s+)?{MISSING}")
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
            if pattern in {SCAN_SOURCE, IMAGE_SOURCE}:
                # Expand explicit denials of a list of formats without negating other formats.
                text = IMAGE_REJECTION.sub(
                    lambda match: ". ".join(f"без {item[0]}" for item in re.finditer(rf"\b{IMAGE_FORMAT}", match[0])),
                    text,
                )
            value = source_status(text, pattern)
            if value != "unmentioned":
                return value
            if pattern == STRUCTURED_FIELDS and field != text:
                return "absent"
        return "unmentioned"

    kind = step["action_type"]
    if kind == "document_analysis":
        scan, image = status(SCAN_SOURCE), status(IMAGE_SOURCE)
        images = next((value for value in ("present", "possible") if value in (scan, image)), "unmentioned")
        formats = (status(STRUCTURED_FIELDS), status(API))
        structured = next((value for value in ("present", "possible") if value in formats), "unmentioned")
        if "possible" in (images, structured) or images == structured == "present":
            return StepEvidence(None, "Уточните по фактическим поступлениям, какие поля вводятся из изображений, "
                                      "а какие уже доступны в структурированном виде.")
        if images == "present":
            media = "изображений" if image == "present" else "сканов"
            return StepEvidence("document_analysis", f"В описании шага указан текущий источник в виде {media}.")
        if structured == "present":
            return StepEvidence("structured_verification", "В описании шага поля уже доступны в структурированном виде.")
        if status(CHECKLIST) == "present":
            return StepEvidence("rule_check", "В описании шага указана проверка комплектности документов.")
        return StepEvidence(None, "Уточните формат документа, источник полей и критерии проверки.")

    if kind in {"other", "rule_check", "data_entry"}:
        classification = status(CLASSIFY) == "present"
        if (classification or status(CODE_ROUTING) == "present") and status(CODE_INPUT) == status(CODE_MAPPING) == "present":
            return StepEvidence("code_routing", "В описании шага категория или направление определяется "
                                                "по коду либо по справочнику.")
        if classification:
            if status(FREE_TEXT) == "present":
                reviewer = "Старший специалист" if source_status(fields[0], SENIOR_REVIEW) == "present" else None
                coverage = status(LABEL_COVERAGE)
                holdout_text = next((field for field in fields if re.search(HOLDOUT, field)), "")
                ready_holdout = (source_status(holdout_text, HOLDOUT) == "present"
                                 and source_status(holdout_text, READY_HOLDOUT) == "present"
                                 and not EMPTY_HOLDOUT.search(holdout_text))
                # A singleton class cannot contribute independent training and validation examples.
                coverage_supported = (coverage == "present" and (not holdout_text or ready_holdout)
                                      or coverage == "unmentioned" and ready_holdout and status(CLASS_COUNTS) == "present")
                if (status(LABELED_HISTORY) == "present" and coverage_supported
                        and status(UNSPLITTABLE_CLASS) not in {"present", "possible"}):
                    return StepEvidence("labeled_classification",
                                        "В описании шага свободный текст относят к категориям. Указана размеченная "
                                        "история с охватом категорий для проверки классификатора.", reviewer)
                return StepEvidence("text_classification",
                                    "В описании шага свободный текст относят к категориям. "
                                    "Уточните число размеченных примеров по классам и наличие отдельной "
                                    "непустой выборки для проверки.", reviewer)
            if kind == "other":
                return StepEvidence(None, "Уточните, определяется ли категория по коду, по смыслу текста или другим способом.")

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
        if status(STRUCTURED_FIELDS) == "present" or status(API) == "present":
            return StepEvidence("structured_verification", "В описании шага поля уже доступны в структурированном виде.")
        if status(FORMAL_RULE) == "present" or status(CHECKLIST) == "present":
            return StepEvidence(kind, "В шаге указаны условия, формулы или перечень для сверки.")
        return StepEvidence(None, "Уточните, какие условия формализованы и какие исключения разбирает специалист.")

    if kind == "notification":
        if status(TEMPLATE_NOTICE) == "present":
            return StepEvidence(kind, "Указан повторяемый формат уведомления.")
        return StepEvidence(None, "Уточните, есть ли утверждённый шаблон и правила подстановки полей.")
    if kind == "other":
        return StepEvidence(None, "Уточните входные данные, результат шага и какая часть работы повторяется.")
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
            if step["automation_policy"] == "manual_only":
                signal.description += " Политика процесса сохраняет ручное выполнение."
                return
            evidence = step_evidence(step)
            if evidence is not None:
                signal.description += " " + evidence.explanation
            return
    if hours >= WORKLOAD_REVIEW_HOURS:
        signals.append(Problem(
            id=f"{step['step_id']}:monthly_workload", step_ids=[step["step_id"]],
            type="monthly_workload", severity="medium",
            evidence={**facts, "processing_min": minutes, "monthly_review_threshold_hours": WORKLOAD_REVIEW_HOURS},
            description=f"Месячная нагрузка шага: {workload} Уточните, какая часть работы повторяется и поддаётся изменению.",
        ))
