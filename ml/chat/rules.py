import re
from collections.abc import AsyncIterator

from app.schemas import ChatRequest, KPIResult


METRICS = {
    "active_minutes": (r"активн|трудозатрат|\bactive\b|processing", "Активная работа", "мин"),
    "waiting_minutes": (r"ожидан|задерж|очеред|waiting", "Ожидание", "мин"),
    "cycle_minutes": (r"цикл|длительност|длится|сколько времени|cycle|duration", "Цикл", "мин"),
    "monthly_labor_hours": (r"час(?:а|ов|ы)?\s+в\s+месяц|monthly hours", "Работа в месяц", "ч"),
    "monthly_labor_cost_rub": (r"стоимост|рубл|руб\b|₽|денежн|деньг|эконом|saving|cost",
                               "Стоимость труда в месяц", "₽"),
}
DELTAS = {
    "active_minutes": "active_saved_per_case_min",
    "cycle_minutes": "cycle_saved_per_case_min",
    "monthly_labor_hours": "monthly_labor_hours_saved",
    "monthly_labor_cost_rub": "gross_labor_saving_rub_per_month",
}


def format_number(value: float) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".").replace(",", "\u202f").replace(".", ",")


def matching_metrics(question: str) -> list[str]:
    return [key for key, (pattern, _, _) in METRICS.items() if re.search(pattern, question)]


def wants_comparison(question: str) -> bool:
    return bool(re.search(r"сравн|разниц|эконом|эффект|сократ|уменьш|сниз|дельт|изменил|compar|saving", question))


def find_step(steps: list[dict], question: str) -> str | None:
    for step in steps:
        identifier = step["step_id"].casefold()
        if step["name"].casefold() in question or re.search(rf"(?<!\w){re.escape(identifier)}(?!\w)", question):
            return step["step_id"]
    return None


def account_line(kpi: KPIResult, metric: str) -> str:
    _, label, unit = METRICS[metric]
    return f"{label} — {format_number(getattr(kpi, metric))} {unit}"


def scope(question: str, prior: str) -> tuple[bool, bool, bool]:
    selection = question
    if not re.search(r"as[- ]?is|to[- ]?be|исходн|сценари|сравн|эконом", question):
        selection += " " + prior
    compare = wants_comparison(question) or (
        not re.search(r"as[- ]?is|to[- ]?be|исходн|сценари", question) and wants_comparison(prior)
    )
    target_only = bool(re.search(r"to[- ]?be|будущ|в сценарии", selection))
    baseline_only = bool(re.search(r"as[- ]?is|исходн", selection))
    return compare, baseline_only, target_only


def kpi_answer(context: ChatRequest, question: str, prior: str, metrics: list[str]) -> str:
    scenario = context.scenario
    compare, baseline_only, target_only = scope(question, prior)
    if scenario is None:
        baseline = "\n".join(account_line(context.original_kpi, metric) for metric in metrics)
        missing = "\nСохранённый To-Be не выбран. Для сравнения укажите сценарий." if compare or target_only else ""
        return "As-Is.\n" + baseline + missing

    if baseline_only and not target_only and not compare:
        return "Исходный As-Is.\n" + "\n".join(account_line(context.original_kpi, key) for key in metrics)
    if target_only and not baseline_only and not compare:
        return f"To-Be «{scenario.name}».\n" + "\n".join(account_line(scenario.to_be_kpi, key) for key in metrics)

    lines = []
    for metric in metrics:
        _, label, unit = METRICS[metric]
        baseline = getattr(scenario.as_is_kpi, metric)
        target = getattr(scenario.to_be_kpi, metric)
        delta = scenario.delta[DELTAS[metric]] if metric in DELTAS else baseline - target
        lines.append(
            f"{label} — As-Is {format_number(baseline)} {unit}, To-Be {format_number(target)} {unit}, "
            f"{'сокращение' if delta >= 0 else 'рост'} {format_number(abs(delta))} {unit}."
        )
    if "monthly_labor_cost_rub" in metrics:
        lines.append("Разница в стоимости — условный валовой эффект от трудозатрат.")
    return "\n".join(lines)


def recommendations_answer(context: ChatRequest, step_id: str | None) -> str:
    if context.analysis is None:
        return "Для процесса пока нет завершённого анализа. Запустите анализ, чтобы получить рекомендации."
    lines = []
    for item in context.analysis.recommendations:
        operations = item.proposed_changes.operations
        if step_id is not None and not any(op.step_id == step_id for op in operations):
            continue
        line = f"{item.technology.value} — {item.reasoning}"
        if item.human_control:
            line += f" Контроль: {item.human_control}"
        lines.append(line)
    if not lines:
        return context.analysis.no_improvement_reason or "Для выбранного шага рекомендаций в анализе нет."
    return "Из завершённого анализа:\n" + "\n".join(lines[:5])



def step_answer(context: ChatRequest, step_id: str, question: str, prior: str) -> str:
    scenario = context.scenario
    compare, baseline_only, target_only = scope(question, prior)
    original = next(step for step in context.source_data["steps"] if step["step_id"] == step_id)

    def describe(label: str, step: dict) -> str:
        return (f"{label}: активная работа — {format_number(step['processing_min'])} мин, "
                f"ожидание — {format_number(step['waiting_min'])} мин.")

    original_line = describe("As-Is", original)
    if scenario is None:
        missing = "\nСохранённый To-Be не выбран." if compare or target_only else ""
        return f"«{original['name']}».\n{original_line}{missing}"
    if baseline_only and not target_only and not compare:
        return f"«{original['name']}».\n{original_line}"
    target = next(step for step in scenario.steps if step["step_id"] == step_id)
    target_line = describe("To-Be", target)
    if target_only and not baseline_only and not compare:
        return f"«{original['name']}».\n{target_line}"
    return f"«{original['name']}».\n{original_line}\n{target_line}"

def answer(context: ChatRequest) -> str:
    question = context.message.casefold()
    previous = next((turn.content.casefold() for turn in reversed(context.history) if turn.role == "user"), "")
    steps = context.source_data["steps"]
    step_id = find_step(steps, question)
    metrics = matching_metrics(question)

    if re.search(r"рекоменд|предложен|автоматиз|recommend", question) or (
        step_id and not metrics and re.search(r"рекоменд|предложен|автоматиз|recommend", previous)
    ):
        return recommendations_answer(context, step_id)
    wants_assumptions = re.search(r"допущен|гипотез|assumption", question)
    asks_why_waiting = "waiting_minutes" in metrics and re.search(r"почему|за счёт|за счет|why", question)
    if wants_assumptions or asks_why_waiting:
        if context.scenario is None:
            return "Для допущений выберите сохранённый сценарий To-Be."
        assumptions = [item["explanation"] for item in context.scenario.assumptions
                       if (step_id is None or item["step_id"] == step_id)
                       and (not asks_why_waiting or item["metric"] == "waiting_min")]
        return "\n".join(assumptions) or "В выбранном сценарии таких допущений нет."
    if re.search(r"узк.*мест|дольше всего|\bbottleneck\b|само[её] долго", question):
        step = max(steps, key=lambda node: node["waiting_min"])
        return f"Самое долгое ожидание в As-Is у шага «{step['name']}» — {format_number(step['waiting_min'])} мин."
    if step_id:
        return step_answer(context, step_id, question, previous)
    if metrics or wants_comparison(question) or re.search(r"\bkpi\b|показател|as[- ]?is|to[- ]?be", question):
        return kpi_answer(context, question, previous, metrics or list(METRICS))
    return (f"О процессе «{context.source_data['name']}» могу пояснить цикл, ожидание, стоимость, "
            "рекомендации и допущения сохранённого сценария. Какой показатель вас интересует?")


async def chat(context: ChatRequest) -> AsyncIterator[str]:
    text = answer(context)
    for offset in range(0, len(text), 120):
        yield text[offset:offset + 120]
