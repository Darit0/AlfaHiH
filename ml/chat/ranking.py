"""Rank saved steps using the metric and version selected by the user."""

import re
from decimal import Decimal

from app.schemas import ChatRequest

RANKING = re.compile(r"узк\w*\s+мест|(?:дольше|больше|длиннее|меньше|быстрее|короче)\s+(?:всех|всего)"
                     r"|максим|миним|наибольш|наименьш"
                     r"|сам\w*\s+(?:долг|длин|длительн|больш|корот|быстр|мал)"
                     r"|\b(?:longest|shortest|bottleneck|largest|maximum|minimum)\b")
MINIMUM = re.compile(r"миним|меньше|наименьш|быстрее|короче|коротк|быстр|мал(?:ый|ая|ое)|shortest|minimum")
METRICS = {
    "processing_min": (r"работ|обработк|активн|трудозатрат|processing|active", "активная работа"),
    "waiting_min": (r"ожидан|очеред|задерж|waiting|queue", "ожидание"),
    "cycle": (r"цикл|суммарн|вместе|cycle|total", "цикл шага"),
}
BASELINE = re.compile(r"as[\s‑–-]?is|исходн|до\s+(?:измен|оптимиз)")
TARGET = re.compile(r"to[\s‑–-]?be|сценари|после\s+(?:измен|оптимиз)")
COMPARE = re.compile(r"сравн|обоих|обеих|compare")
FOLLOWUP = re.compile(r"^(?:(?:а|и|тогда|теперь|по|для|в|у|про|именно|из|на|же|сравни|"
                      r"метрик\w*|показател\w*|шаг\w*|время|времени|длительност\w*|"
                      r"обоих|верси\w*|вариант\w*|обеих|каком|где|наибольш\w*)\s+)*$")


def metrics_in(question: str) -> list[str]:
    return [key for key, (pattern, _) in METRICS.items() if re.search(pattern, question)]


def followup(question: str) -> bool:
    selected = metrics_in(question)
    if not (selected or BASELINE.search(question) or TARGET.search(question) or COMPARE.search(question)):
        return False
    rest = re.sub(r"\b(?:as[\s‑–-]?is|to[\s‑–-]?be|исходн\w*|сценари\w*)\b", " ", question)
    for key in selected:
        rest = re.sub(r"\b(?:" + METRICS[key][0] + r")\w*\b", " ", rest)
    rest = re.sub(r"[\s?,.!:«»]+", " ", rest).strip()
    return bool(FOLLOWUP.fullmatch(rest + " " if rest else ""))


def step_value(step: dict, metric: str) -> Decimal:
    if metric == "cycle":
        return Decimal(str(step["processing_min"])) + Decimal(str(step["waiting_min"]))
    return Decimal(str(step[metric]))


def ranking_answer(context: ChatRequest, question: str) -> str | None:
    turns = [question]
    fresh_ranking = bool(RANKING.search(question))
    if not fresh_ranking and not followup(question):
        return None
    if not fresh_ranking or question.startswith(("а ", "и ", "тогда ")):
        for turn in reversed(context.history):
            if turn.role != "user":
                continue
            previous = turn.content.casefold()
            turns.append(previous)
            if RANKING.search(previous):
                break
            if not followup(previous):
                turns.pop()
                break
        if not any(RANKING.search(q) for q in turns):
            return None
    selected = next((m for q in turns if (m := metrics_in(q))), [])
    if len(selected) != 1:
        return "Какой показатель шага сравнить — активную работу, ожидание или полный цикл (работа и ожидание)?"
    metric = selected[0]
    version = next((q for q in turns if BASELINE.search(q) or TARGET.search(q) or COMPARE.search(q)), "")
    both = COMPARE.search(version) or (BASELINE.search(version) and TARGET.search(version))
    minimum = bool(MINIMUM.search(next(q for q in turns if RANKING.search(q))))
    lines = []
    versions = []
    if both or BASELINE.search(version) or (not TARGET.search(version) and not context.scenario):
        versions.append(("As-Is", context.source_data["steps"]))
    if both or TARGET.search(version) or (not BASELINE.search(version) and context.scenario):
        versions.append(("To-Be", context.scenario.steps if context.scenario else []))
    for label, steps in versions:
        if not steps:
            lines.append(f"{label} — для сравнения выберите сохранённый сценарий.")
            continue
        scores = [(step_value(step, metric), step) for step in steps]
        best = (min if minimum else max)(score for score, _ in scores)
        names = ", ".join(f"«{step['name']}» ({step['step_id']})" for score, step in scores if score == best)
        minutes = format(best, "f")
        if "." in minutes:
            minutes = minutes.rstrip("0").rstrip(".")
        lines.append(f"{label}, {METRICS[metric][1]}: {'минимум' if minimum else 'максимум'} — "
                     f"{minutes.replace('.', ',')} мин. {names}.")
    return "\n".join(lines)
