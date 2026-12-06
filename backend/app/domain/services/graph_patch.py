import re
from copy import deepcopy
from decimal import Decimal

from app.domain.services.calculator import number
from app.domain.services.graph_validator import validate_process
from app.domain.services.validation import DomainError, TO_BE_VALIDATOR, validate_schema


AUTOMATED_EXCLUSIONS = {"manual", "none"}
OVERRIDE_VALIDATOR = TO_BE_VALIDATOR.evolve(schema=TO_BE_VALIDATOR.schema["properties"]["step_overrides"])
NO_HUMAN_REVIEW = re.compile(
    r"без (?:обязательн\w+ )?(?:проверк\w*|подтвержден\w*|участи\w*|контрол\w*)"
    r"|without (?:mandatory )?(?:human|manual) (?:review|approval|verification|oversight)"
    r"|no human (?:review|approval|verification|oversight)",
    re.IGNORECASE,
)
PREPARATION = re.compile(
    r"\b(?:заполня\w*|заполнен\w*|предзаполн\w*|извлека\w*|распозна\w*|черновик\w*|"
    r"prefill\w*|extract\w*|draft\w*)\b", re.IGNORECASE,
)
FINAL_ACTION = re.compile(
    r"решени\w*|утвержд\w*|одобр\w*|переда\w*|выпуск\w*|approv\w*|decision|release\w*", re.IGNORECASE,
)
REVIEW_EVIDENCE = re.compile(
    r"проверк|проверя|сверк|сверя|подтверж|утвержд|подпис|визир|согласов|ответственн|"
    r"специалист|оператор|сотрудник|эксперт|аналитик|руководител|исполнител|комисси|"
    r"начальник|дежурн|бухгалтер|менеджер|инспектор|аудитор|контрол[её]р|"
    r"review|verif|approv|sign.?off|supervisor|operator|specialist|officer|manager", re.I,
)
PLACEHOLDER_CONTROL = re.compile(
    r"(?:да|нет|yes|no|n/a|tbd|контроль|review|позже|пока неизвестно|"
    r"(?:уточним|решим|определим)(?:\s+(?:позже|потом|дополнительно|на пилоте|после пилота))?|"
    r"to be (?:determined|confirmed|decided))", re.IGNORECASE,
)
AUTONOMOUS_DECISION = re.compile(
    r"(?:финальн\w+|окончательн\w+) решени\w+ (?:принимается|утверждается) автоматически"
    r"|автоматически (?:принимает|утверждает) (?:финальн\w+|окончательн\w+) решени\w+"
    r"|(?:финальн\w+|окончательн\w+) решени\w+ (?:принимает|утверждает) (?:система|алгоритм|модель)"
    r"|автономн\w+ (?:финальн\w+ |окончательн\w+ )?(?:решени\w+|утвержден\w+)"
    r"|automatically (?:makes?|takes?|approves?) (?:the )?final decision"
    r"|(?:итог\w*|финальн\w+|окончательн\w+)\s+(?:решени\w+\s+)?"
    r"(?:принимает|утверждает|одобряет)\s+(?:система|алгоритм|модель)"
    r"|(?:финальн\w+|окончательн\w+) решени\w+ (?:система|алгоритм|модель) (?:принимает|утверждает)"
    r"|(?:система|алгоритм|модель) (?:сама |самостоятельно )?(?:принимает|утверждает) (?:итог|финальн\w+ решени|окончательн\w+ решени)"
    r"|autonomous final decision|final decision is (?:made|approved) automatically",
    re.IGNORECASE,
)
PROHIBITION = re.compile(
    r"нельзя|запрещ|недопустим|невозможн|нет (?:передач|допуск|доступ)"
    r"|не (?:использу|переда|допуска|принима|утвержда|сохраня|предлага|автомат)"
    r"|must not|cannot|prohibit|never",
    re.IGNORECASE,
)
MANUAL_EXECUTION = re.compile(
    r"автомат(?:ически|изация|изировать) (?:самого |самой )?(?:выполн\w*|согласу\w*|утверж\w*)"
    r"|automatically (?:executes?|approves?)",
    re.IGNORECASE,
)
WAITING_FROM_ACTIVE = re.compile(
    r"ожидани\w* (?:\w+ ){0,2}(?:сокращ\w*|снижа\w*)(?: \w+){0,2}"
    r",? (?:потому что|вследствие того что|за счёт того, что) [^.;]{0,40}(?:активн\w+ работ\w*|активн\w+ врем\w*)"
    r"|waiting (?:time )?(?:decreases?|falls?) (?:only )?because [^.;]{0,35}"
    r"(?:active (?:time|work)|processing time)",
    re.IGNORECASE,
)
FASTER_PROCESSING = re.compile(
    r"(?:сверк|обработк|проверк|ввод|работ|выполн|операци|processing|review|active work)\w*"
    r"[^.;]{0,35}(?:быстрее|ускор|меньше времени|сократ|faster|quicker)"
    r"|(?:ускор\w*|быстр\w*) (?:ручн\w+ )?(?:сверк|обработк|проверк|ввод|работ)\w*", re.I,
)
QUEUE_REDUCTION = re.compile(
    r"(?:очеред|ожидани|waiting|queue)\w*[^.;]{0,30}(?:сократ|сокращ|уменьш|сниз|снижа|короче|shorter|decreas)"
    r"|(?:сокращ|уменьш|сниж)\w* (?:времени )?(?:очеред|ожидани)\w*", re.I,
)
QUEUE_MECHANISM = re.compile(
    r"(?:кажд\w+|раз в|раза в) (?:\d+ )?(?:час|смен|день|минут)\w*"
    r"|\b(?:ежечасн|почасов)\w*"
    r"|(?:раньше|до начала|(?:более )?ранн\w*)[^.;]{0,25}(?:окн|пакет|рейс|отправк)"
    r"|(?:earlier|next) (?:batch|dispatch|window)|(?:hourly|daily) (?:batch|dispatch|triage)", re.I,
)


def waiting_depends_only_on_processing(reason: str) -> bool:
    clauses = re.split(r"[.;!?]|\b(?:но|однако|but)\b", reason, flags=re.I)
    if any(QUEUE_MECHANISM.search(clause) and not re.search(
            r"\b(?:не (?:попад|успев|меня|буд|разбира)|неизменн|без изменени|cannot|unchanged)", clause, re.I)
           for clause in clauses):
        return False
    if _explicit_violation(WAITING_FROM_ACTIVE, reason):
        return True
    return bool(FASTER_PROCESSING.search(reason) and QUEUE_REDUCTION.search(reason)
                and re.search(r"поэтому|потому что|так как|за сч[её]т|благодаря|значит|because|therefore", reason, re.I))


def overrides_from_operations(operations: list[dict]) -> list[dict]:
    return [{key: value for key, value in operation.items() if key != "op"} for operation in operations]


def merge_overrides(existing: list[dict], changes: list[dict]) -> list[dict]:
    validate_schema(changes, OVERRIDE_VALIDATOR, "TO_BE_SCHEMA")
    updates = _indexed_overrides(changes)
    return list(({item["step_id"]: item for item in existing} | updates).values())


def _indexed_overrides(overrides: list[dict]) -> dict[str, dict]:
    indexed = {}
    for item in overrides:
        step_id = item["step_id"]
        if step_id in indexed:
            raise DomainError("DUPLICATE_OVERRIDE", "Для шага задано несколько изменений.", [{"step_id": step_id}])
        indexed[step_id] = item
    return indexed


def _validate_text(override: dict) -> None:
    for field in ("rationale", "processing_assumption", "waiting_assumption", "human_control"):
        if field in override and not override[field].strip():
            raise DomainError("EMPTY_EXPLANATION", "Обоснование должно содержать текст.", [
                {"step_id": override["step_id"], "field": field}
            ])


def _explicit_violation(pattern: re.Pattern, text: str) -> bool:
    for clause in re.split(r"[.;]", text):
        match = pattern.search(clause)
        if match is None:
            continue
        if pattern is NO_HUMAN_REVIEW:
            if not PROHIBITION.search(clause):
                return True
            continue
        context = clause[:match.start()].split(",")[-1]
        continuation = clause[match.end():].split(",")[0]
        stated_prohibition = PROHIBITION.search(context) or re.match(
            r"(?: \w+){0,3} (?:не предлагается|не допускается|запрещена|недопустима)\b",
            continuation,
            re.IGNORECASE,
        )
        if not stated_prohibition and not re.search(r"\bне $", context, re.IGNORECASE):
            return True
    return False


def contradicts_review(text: str, *, required_role: str | None = None) -> bool:
    has_description = False
    for clause in re.split(r"[.;!?\n]|,\s*(?=(?:а\s+|но\s+)?(?:итог|решение|результат|специалист|сотрудник))",
                           text, flags=re.IGNORECASE):
        if _explicit_violation(AUTONOMOUS_DECISION, clause):
            return True
        if _explicit_violation(NO_HUMAN_REVIEW, clause):
            if not PREPARATION.search(clause) or FINAL_ACTION.search(clause):
                return True
            continue
        if REVIEW_EVIDENCE.search(clause) or (required_role and required_role.casefold() in clause.casefold()):
            has_description = True
    return required_role is not None and not has_description


def _apply_override(original: dict, step: dict, override: dict) -> None:
    _validate_text(override)
    automated = override["technology"] not in AUTOMATED_EXCLUSIONS
    step_id = original["step_id"]
    detail = [{"step_id": step_id}]
    policy = original["automation_policy"]
    if policy == "manual_only" and (
        automated or any(_explicit_violation(MANUAL_EXECUTION, override.get(field, ""))
                         for field in ("rationale", "processing_assumption"))
    ):
        raise DomainError("MANUAL_ONLY", "Технология недопустима для ручного шага.", detail)
    if policy == "human_review" and automated:
        control = override.get("human_control")
        if (not control
                or PLACEHOLDER_CONTROL.fullmatch(control.strip().rstrip(".!?").strip())
                or contradicts_review(control, required_role=original["role"]) or contradicts_review(override["rationale"])):
            raise DomainError("HUMAN_REVIEW_REQUIRED",
                              "Укажите роль проверяющего или способ подтверждения результата до передачи дальше.",
                              detail)

    for metric in ("processing", "waiting"):
        field = f"{metric}_min"
        factor = f"{metric}_factor"
        if field in override:
            step[field] = override[field]
        elif factor in override and override[factor] != 1:
            step[field] = number(Decimal(str(original[field])) * Decimal(str(override[factor])))
    if step["waiting_min"] < original["waiting_min"] and waiting_depends_only_on_processing(
            override["waiting_assumption"]):
        raise DomainError("WAITING_ASSUMPTION_REQUIRED",
                          "Укажите, что изменит очередь: например, частоту разбора или окно отправки.", detail)
    if policy == "manual_only":
        if step["processing_min"] != original["processing_min"]:
            raise DomainError("MANUAL_TIME_FIXED", "Активное время ручного шага должно сохраняться.", detail)
        if (step["waiting_min"] != original["waiting_min"]
                and _explicit_violation(MANUAL_EXECUTION, override["waiting_assumption"])):
            raise DomainError("MANUAL_WAITING_POLICY", "Изменение ожидания требует организационной гипотезы.", detail)


def apply_overrides(source: dict, overrides: list[dict]) -> tuple[dict, list[dict]]:
    validate_schema(overrides, OVERRIDE_VALIDATOR, "TO_BE_SCHEMA")
    indexed = _indexed_overrides(overrides)
    unknown = indexed.keys() - {step["step_id"] for step in source["steps"]}
    if unknown:
        raise DomainError("UNKNOWN_STEP", "Изменение указывает на неизвестный шаг.", [
            {"step_id": step_id} for step_id in sorted(unknown)
        ])
    target = deepcopy(source)
    decisions = []
    for original, step in zip(source["steps"], target["steps"], strict=True):
        step_id = original["step_id"]
        override = indexed.get(step_id)
        if override is not None:
            _apply_override(original, step, override)
        manual = original["automation_policy"] == "manual_only"
        decisions.append({
            "step_id": step_id,
            "technology": override["technology"] if override else ("manual" if manual else "none"),
            "rationale": override["rationale"] if override else (
                "Действует политика ручного выполнения." if manual else "Для шага не задано изменение."
            ),
            "override_assigned": override is not None,
            "human_control": override.get("human_control") if override else None,
        })
    return validate_process(target), decisions
