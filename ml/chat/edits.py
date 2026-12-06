"""Resolve explicit user edits against saved process steps without a model."""

import re
from math import isfinite

from app.application.chat_tools import preview_step_update
from app.domain.services.validation import DomainError
from app.schemas import ChatRequest, ChatStepUpdate

JUSTIFICATION = re.compile(
    r"\b(?:(?:гипотеза|обоснование|допущение|причина|assumption|reason)\s*[:—–-]\s*"
    r"|(?:потому что|так как|because)\s+)(?P<text>\S[\s\S]*)", re.I,
)
EDIT = re.compile(
    r"^\s*(?:пожалуйста[, ]+)?(?:(?:поставь|установи|измени|поменяй|замени|выставь|задай|"
    r"сократи|уменьши|увеличь|зафиксируй|сделай)(?:те)?|(?:хочу|можешь|можете|можно)\s+"
    r"(?:поставить|установить|изменить|поменять|задать)|set|change|update)\b", re.I,
)
NUMBER = r"\d+(?:[.,]\d+)?"
MINUTES = re.compile(rf"(?<![\w.,+−–—-])({NUMBER})\s*(?:мин(?:ут[ауы]?)?|minutes?|mins?)\b", re.I)
# Only the vocabulary of a single direct time assignment may surround the step and value.
DIRECT_WORDS = re.compile(r"(?:активн(?:ое|ого|ую|ой)|врем(?:я|ени)|работ(?:а|у|ы|е)|обработк[аиу]|"
                          r"длительност[ьи]|шаг(?:е|а|у)?|этап(?:е|а|у)?|для|у|в|до|по|на|"
                          r"пожалуйста|active|processing|time|step|for|of|the|to|at)\b", re.I)
RELATIVE_VERB = re.compile(r"\b(?:сократи|уменьши|увеличь)(?:те)?\b", re.I)
CLARIFY = ("Укажите один существующий шаг, одно итоговое значение активного времени в минутах "
           "и своё обоснование. Например, «Поставь S2 15 минут. Гипотеза: замер пилота».")


def step_pattern(step: dict) -> str:
    return r"(?<!\w)(?:" + "|".join(re.escape(step[key]) for key in ("step_id", "name")) + r")(?!\w)"


def mentioned_steps(steps: list[dict], question: str) -> list[dict]:
    return [step for step in steps if re.search(step_pattern(step), question, re.I)]


def edit_reply(context: ChatRequest) -> str | ChatStepUpdate | None:
    reason = JUSTIFICATION.search(context.message)
    command = context.message[:reason.start()] if reason else context.message
    if reason and not command.strip():
        previous = next((turn.content for turn in reversed(context.history) if turn.role == "user"), "")
        if not JUSTIFICATION.search(previous):
            command = previous
    verb = EDIT.search(command)
    if not verb:
        return None
    if not context.scenario:
        return "Для предпросмотра выберите сохранённый сценарий To-Be."
    if not context.supports_proposals:
        return "Для правки используйте ручной редактор To-Be или чат с поддержкой карточек предпросмотра."
    steps = mentioned_steps(context.source_data["steps"], command)
    if len(steps) != 1:
        return CLARIFY
    # Strip the matched identifier/name before counting numeric expressions (step IDs can be numeric).
    intent = re.sub(step_pattern(steps[0]), " ", command[verb.end():], flags=re.I)
    if re.search(r"\b(?:ожидани\w*|очеред\w*|waiting|queue|цикл\w*|cycle)\b", intent, re.I):
        return "Чат поддерживает правку активного времени. Ожидание можно изменить в ручном редакторе To-Be."
    value = MINUTES.search(intent)
    if not reason or value is None:
        return CLARIFY
    before = intent[:value.start()]
    directional = RELATIVE_VERB.search(verb[0])
    if re.search(r"\bна\s*$", before, re.I) or (directional and not re.search(r"\bдо\s*$", before, re.I)):
        return CLARIFY
    surrounding = before + " " + intent[value.end():]
    remainder = DIRECT_WORDS.sub("", surrounding)
    if not re.fullmatch(r"[\s.,:«»\"()]*", remainder):
        return CLARIFY
    minutes = float(value[1].replace(",", "."))
    if not isfinite(minutes):
        return CLARIFY
    candidate = ChatStepUpdate(step_id=steps[0]["step_id"], processing_min=minutes,
                               processing_assumption=reason["text"].strip())
    try:
        preview = preview_step_update(context, **candidate.model_dump())
    except DomainError as error:
        return error.message
    if directional and (minutes > preview["before"]) != directional[0].casefold().startswith("увеличь"):
        return "Указанное итоговое время противоречит направлению изменения. Уточните целевое время шага."
    return candidate
