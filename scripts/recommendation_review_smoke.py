"""Independent domain cases for the new provider. Use only a disposable Backend database."""

import argparse
from copy import deepcopy

from smoke import Smoke, check, metrics


def step(step_id, name, kind, work, wait, policy="allow", description=""):
    return {
        "step_id": step_id, "name": name, "role": "Специалист", "action_type": kind,
        "processing_min": work, "waiting_min": wait, "automation_policy": policy,
        "description": description,
    }


def process(label, steps):
    steps = deepcopy(steps)
    for index, item in enumerate(steps):
        item["next_steps"] = [next_step["step_id"] for next_step in steps[index + 1:index + 2]]
    return {
        "process_id": f"architect-smoke-{label}", "name": label,
        "monthly_volume": 120, "hourly_cost_rub": 1500, "steps": steps,
    }


def cases():
    yield "Холодовая логистика", [
        step("cold-data", "Получить журнал температуры", "data_lookup", 32, 0,
             description="Регулярная выгрузка из реестра экспедитора."),
        step("cold-check", "Сверить пороги", "rule_check", 12, 0,
             description="Фиксированные условия проверки."),
        step("cold-release", "Разрешить приёмку", "approval", 6, 90, "manual_only"),
    ], [("cold-data", "rules_api"), ("cold-check", "rules_api")], {("cold-release", "waiting_time")}
    yield "ТО оборудования", [
        step("lockout", "Проверить допуск и выполнить остановку", "expert_judgment", 55, 0, "manual_only"),
        step("start", "Восстановить питание", "approval", 12, 0, "manual_only"),
    ], [], {("lockout", "active_time")}
    yield "Лабораторная очередь", [
        step("queue", "Дождаться освобождения стенда", "other", 0, 360),
        step("control", "Проверить установку", "other", 3, 0),
    ], [], {("queue", "waiting_time")}
    yield "Короткий процесс", [
        step("one", "Принять заявку", "data_entry", 1, 0),
        step("two", "Отправить уведомление", "notification", 2, 0),
    ], [], set()
    yield "Электронные заявки без сканов", [
        step("structured", "Проверить поля", "document_analysis", 40, 0, "human_review",
             "Сканы отсутствуют. Все поля уже доступны в структурированной таблице."),
        step("confirm", "Подтвердить заявку", "approval", 5, 0, "manual_only"),
    ], None, {("structured", "active_time")}


def run(base_url):
    smoke = Smoke(base_url)
    failures = 0
    for label, steps, expected, required_signals in cases():
        try:
            source = process(label, steps)
            smoke.sources[label] = source
            path = smoke.process_path(label)
            analysis, states = smoke.analyze(label)
            result = analysis["result"]
            techniques = [
                (op["step_id"], op["technology"])
                for recommendation in result["recommendations"]
                for op in recommendation["proposed_changes"]["operations"]
            ]
            signals = {(item["step_ids"][0], item["type"]) for item in result["problems"]}
            active = sum(item["processing_min"] for item in steps)
            waiting = sum(item["waiting_min"] for item in steps)
            scenario = smoke.request("POST", path + "/scenarios", {
                "name": "Architect smoke", "analysis_id": analysis["id"],
                "recommendation_ids": [item["id"] for item in result["recommendations"]],
            }, 201)
            metrics(scenario["comparison"]["to_be"], {
                "active_minutes": active, "waiting_minutes": waiting, "cycle_minutes": active + waiting,
                "monthly_labor_cost_rub": 3000 * active,
            })
            check(smoke.request("GET", path)["source_data"] == source, "As-Is изменился")
            check(scenario["graph"]["edges"] == smoke.processes[label]["graph"]["edges"], "Изменились связи")
            check("active_share_threshold" in result["criteria"], "Запущен прежний провайдер")
            check(required_signals <= signals, f"Ожидались сигналы {required_signals}, получены {signals}")
            check(expected is None or techniques == expected, f"Ожидалось {expected}, получено {techniques}")
            check(expected != [] or result.get("no_improvement_reason"), "Нет причины отказа")
            if expected is None:
                check(not any("ocr" in tech for _, tech in techniques),
                      f"Вход прямо исключает сканы, однако рекомендовано {techniques}")
            print(f"PASS {label}: {active}/{waiting}/{active + waiting} мин; {techniques}; {states}", flush=True)
        except (AssertionError, KeyError) as error:
            failures += 1
            print(f"FAIL {label}: {error}", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url", help="URL тестового Backend, например http://127.0.0.1:18083")
    raise SystemExit(run(parser.parse_args().base_url))
