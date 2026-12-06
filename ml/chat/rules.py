import re
from collections.abc import AsyncIterator
from decimal import Decimal

from app.schemas import ChatRequest, ChatStepUpdate, KPIResult
from ml.chat.edits import edit_reply, mentioned_steps
from ml.chat.ranking import ranking_answer, step_value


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


def format_number(value: float | Decimal) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".").replace(",", "\u202f").replace(".", ",")


def matching_metrics(question: str) -> list[str]:
    return [key for key, (pattern, _, _) in METRICS.items() if re.search(pattern, question)]


def wants_comparison(question: str) -> bool:
    return bool(re.search(r"сравн|разниц|эконом|эффект|сократ|уменьш|сниз|дельт|изменил|compar|saving", question))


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
                f"ожидание — {format_number(step['waiting_min'])} мин, "
                f"цикл шага — {format_number(step_value(step, 'cycle'))} мин.")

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
    matches = mentioned_steps(steps, question)
    step_id = matches[0]["step_id"] if len(matches) == 1 else None
    ranked = ranking_answer(context, question)
    if ranked:
        return ranked
    if len(matches) > 1:
        return "Укажите один шаг для разбора или спросите, у какого шага максимальная работа, ожидание или цикл."
    if step_id is None and re.search(r"\b(?:s\d+|шаг\w*\s+\d+)\b", question):
        return "Указанный шаг отсутствует. Уточните его идентификатор или название."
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
    if step_id:
        step = matches[0]
        if re.search(r"исполнител|роль|кто|ответственн|actor|role", question):
            return f"«{step['name']}» ({step_id}). Исполнитель — {step['role']}."
        if re.search(r"технолог|обоснован|контрол", question):
            if context.scenario is None:
                return "Для просмотра выбранной технологии и её обоснования выберите сохранённый To-Be."
            decision = next(item for item in context.scenario.step_decisions if item["step_id"] == step_id)
            return "\n".join(str(decision[k]) for k in ("technology", "rationale", "human_control") if decision.get(k))
        return step_answer(context, step_id, question, previous)
    if re.search(r"перечисли|список|какие|сколько", question) and re.search(r"\bшаг(?:и|ов|а)?\b", question):
        return f"Шагов — {len(steps)}.\n" + "\n".join(f"{step['step_id']} — {step['name']}" for step in steps)
    if re.search(r"об[ъь][её]м|заявок|ставк", question) and not metrics:
        params = context.source_data
        if context.scenario and scope(question, prior=previous)[2]:
            params = context.scenario.comparison_context.model_dump()
        return (f"Объём — {format_number(params['monthly_volume'])} заявок в месяц. "
                f"Ставка — {format_number(params['hourly_cost_rub'])} ₽/ч.")
    if metrics or wants_comparison(question) or re.search(r"\bkpi\b|показател|as[- ]?is|to[- ]?be", question):
        return kpi_answer(context, question, previous, metrics or list(METRICS))
    return guidance(context)


def guidance(context: ChatRequest) -> str:
    return (f"О процессе «{context.source_data['name']}» могу пояснить цикл, ожидание, стоимость, "
            "рекомендации и допущения сохранённого сценария. Какой показатель вас интересует?")


# Everything outside this qualitative intent stays local, including unrecognised factual questions.
ADVICE = re.compile(r"\b(?:предложи(?:те)?|придумай(?:те)?|посоветуй(?:те)?|составь(?:те)?|спланируй(?:те)?|"
                    r"помоги(?:те)?|подскажи(?:те)?|suggest|brainstorm)\b.{0,90}"
                    r"\b(?:план|вопрос\w*|пилот\w*|иде[июя]\w*|метод\w*|способ\w*|подход\w*|интервью|эксперимент\w*)\b"
                    r"|\b(?:как (?:лучше |можно )?(?:проверить|снизить|сократить|организовать|провести|спланировать|"
                    r"выбрать|оценить|улучшить|собрать|подтвердить|подойти)|какие вопросы (?:задать|стоит)|что учесть"
                    r"|how (?:should|can) (?:i|we))\b")
FACT_REQUEST = re.compile(r"\b(?:сколько|каков\w*|покажи(?:те)?|назови(?:те)?|перечисли(?:те)?|чему рав\w*|"
                          r"какой шаг|на каком шаге|сравни(?:те)?|рассчитай(?:те)?|посчитай(?:те)?|вычисли(?:те)?|"
                          r"выведи(?:те)?|оцени(?:те)?|what is|how many|how much|calculate|compare|kpi|кпи)\b"
                          r"|максим|миним|дольше всего|(?:денежн\w*|экономическ\w*)\s+эффект|экономи[яию]"
                          r"|\d(?:[.,]\d+)?\s*(?:мин|час|руб|₽|%|заяв|minutes?|hours?|rub)")


def local_turn(context: ChatRequest) -> str | ChatStepUpdate | None:
    edit = edit_reply(context)
    if edit is not None:
        return edit
    question = context.message.casefold()
    if ADVICE.search(question) and not FACT_REQUEST.search(question):
        return None
    return answer(context)


async def local_fragments(reply: str | ChatStepUpdate) -> AsyncIterator[str | ChatStepUpdate]:
    if isinstance(reply, ChatStepUpdate):
        yield "Предпросмотр готов. Проверьте карточку и подтвердите правку, чтобы сохранить её."
        yield reply
    else:
        for offset in range(0, len(reply), 120):
            yield reply[offset:offset + 120]


async def chat(context: ChatRequest) -> AsyncIterator[str | ChatStepUpdate]:
    async for fragment in local_fragments(local_turn(context) or guidance(context)):
        yield fragment
