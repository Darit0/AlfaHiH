"""Independent acceptance examples from the published analysis and To-Be rules."""

import json
import math
import unittest
from copy import deepcopy
from pathlib import Path
from uuid import UUID

from app.application.analyses import prepare_request, prepare_result
from app.domain.entities.records import ProcessSnapshot
from app.domain.services.calculator import calculate, parameters
from app.domain.services.graph_validator import validate_process
from app.domain.services.validation import DATASETS
from ml.analysis.recommendation_engine import analyze
from ml.analysis.rules import analyze as analyze_rules
from app.schemas import Technology


UNCHANGED_TECHNOLOGIES = {Technology.NONE, Technology.MANUAL}


def step(step_id, action_type, processing=0, waiting=0, **details):
    return {
        "step_id": step_id,
        "name": f"Операция {step_id}",
        "role": "Оператор",
        "action_type": action_type,
        "automation_policy": "allow",
        "processing_min": processing,
        "waiting_min": waiting,
        **details,
    }


def linear(*steps):
    return {
        "process_id": "equipment-return",
        "name": "Возврат лабораторного оборудования",
        "monthly_volume": 240,
        "hourly_cost_rub": 600,
        "steps": [
            item | {"next_steps": [steps[index + 1]["step_id"]] if index + 1 < len(steps) else []}
            for index, item in enumerate(steps)
        ],
    }


def request_for(source):
    graph = validate_process(source)
    kpi = calculate(source["steps"], parameters(source))
    snapshot = ProcessSnapshot(UUID(int=1), source["name"], source, graph, kpi)
    return prepare_request(snapshot, [])


def operations(result):
    return [
        operation
        for recommendation in result.recommendations
        for operation in recommendation.proposed_changes.operations
    ]


def problems_of(result, signal):
    return [problem for problem in result.problems if signal in problem.type]


def numbers_in(evidence):
    for value in evidence.values():
        if isinstance(value, dict):
            yield from numbers_in(value)
        elif type(value) in (float, int):
            yield value


def repeated_notice(step_id, processing):
    return step(
        step_id,
        "notification",
        processing=processing,
        description="Однотипное уведомление по утверждённому шаблону с подстановкой полей.",
    )


class RecommendationEngineAcceptance(unittest.TestCase):
    def test_both_providers_choose_document_tools_from_the_source(self):
        examples = (
            ("Сканы отсутствуют. Все поля в структурированной таблице.", Technology.RULES_API),
            ("Работаем без сканов, данные приходят из API.", Technology.RULES_API),
            ("Обрабатываем формы через API без сканирования.", Technology.RULES_API),
            ("Поля перепечатывают со сканов, результаты сверяет специалист.", Technology.OCR_LLM_HUMAN_REVIEW),
            ("Получаем сканы документов. Возможны ошибки при сверке.", Technology.OCR_LLM_HUMAN_REVIEW),
            ("Проверяем документы в PDF.", None),
            ("Только текстовый PDF. Сканы документов не требуются.", None),
            ("При необходимости возможна обработка сканов.", None),
            ("Документы принимают без сканирования.", None),
            ("Изучаем неструктурированные документы.", None),
            ("Получена неструктурированная таблица.", None),
            ("Таблица не структурирована.", None),
            ("Неизвестно, приходят ли сканы.", None),
            ("Доступны сканы и таблица полей.", None),
        )
        for provider in (analyze_rules, analyze):
            for description, expected in examples:
                with self.subTest(provider=provider.__module__, description=description):
                    source = linear(step("docs", "document_analysis", processing=18,
                                         description=description, automation_policy="human_review"))
                    result = provider(request_for(source))
                    if expected is None:
                        self.assertFalse(result.recommendations)
                        self.assertIn("Уточните", result.problems[0].description)
                    else:
                        self.assertEqual([r.technology for r in result.recommendations], [expected])
                        recommendation = result.recommendations[0]
                        self.assertTrue(recommendation.human_control)
                        self.assertTrue(recommendation.limitations)
                        self.assertIn("В описании", recommendation.reasoning)

    def assert_technology(self, action, name, description, expected, policy="allow"):
        for provider in (analyze_rules, analyze):
            with self.subTest(provider=provider.__module__, name=name, description=description, policy=policy):
                source = linear(step("x", action, processing=20, name=name,
                                     description=description, automation_policy=policy))
                result = provider(request_for(source))
                if expected is None:
                    self.assertFalse(result.recommendations)
                    self.assertTrue(result.problems)
                    self.assertEqual(prepare_result(source, result)["preview"]["kpi"]["active_minutes"], 20)
                else:
                    [recommendation] = result.recommendations
                    self.assertEqual(recommendation.technology, expected)
                    self.assertTrue(recommendation.limitations)
                    self.assertTrue(recommendation.reasoning)
                    self.assertIsNone(operations(result)[0].processing_min)
                    if expected in {Technology.LLM_ASSISTANT, Technology.OCR_LLM_HUMAN_REVIEW}:
                        self.assertTrue(recommendation.human_control)
                    self.assertEqual(prepare_result(source, result)["rejected_recommendations"], [])

    def test_reporting_requires_evidence_of_template_or_original_text(self):
        cases = (
            ("Сводка", "Фиксированные числовые поля. Текстовые комментарии не предусмотрены.", Technology.TEMPLATE_AUTOMATION),
            ("Сводка", "Комментарии выбираются из справочника.", Technology.TEMPLATE_AUTOMATION),
            ("Сводка", "Аналитик пишет текстовые комментарии к отклонениям.", Technology.LLM_ASSISTANT),
            ("Подготовка авторского текста", "Сотрудник сверяет итоги.", Technology.LLM_ASSISTANT),
            ("Подготовка текста комментариев", "Комментарии отсутствуют. Заполняется шаблон.", Technology.TEMPLATE_AUTOMATION),
            ("Сводка", "У формы есть поле комментария.", None),
            ("Сводка", "После внедрения аналитик будет писать свободный текст.", None),
            ("Сводка", "Если потребуется, аналитик составит текстовый комментарий.", None),
            ("Сводка", "В шаблон добавляется авторский текст.", None),
            ("Сводка", "Отчёт готов.", None),
        )
        for name, description, expected in cases:
            self.assert_technology("reporting", name, description, expected)

    def test_document_source_in_title_respects_current_description(self):
        title = "Перенос полей со сканов"
        self.assert_technology("document_analysis", title, "Оператор сверяет поля.", Technology.OCR_LLM_HUMAN_REVIEW)
        self.assert_technology("document_analysis", title, "Сканов нет. Поля поступают в таблице.", Technology.RULES_API)
        self.assert_technology("document_analysis", title, "Сканы планируется получать после внедрения.", None)
        self.assert_technology("document_analysis", "Проверка", "Входят таблицы. API недоступен.", Technology.RULES_API)

    def test_semantic_review_fixtures_keep_times_and_control(self):
        fixtures = Path(__file__).parent / "fixtures" / "semantic"
        for expected in json.loads((fixtures / "expectations.json").read_text(encoding="utf-8")):
            with self.subTest(case=expected["input"]):
                source = json.loads((fixtures / expected["input"]).read_text(encoding="utf-8"))
                request = request_for(source)
                result = analyze(request)
                signal = next(problem for problem in result.problems
                              if expected["step_id"] in problem.step_ids and problem.type == expected["required_signal"])
                ops = [op for op in operations(result) if op.step_id == expected["step_id"]]
                if expected["expect_diagnostic_only"]:
                    self.assertFalse(ops)
                else:
                    [op] = ops
                    [recommendation] = [item for item in result.recommendations if signal.id in item.problem_ids]
                    self.assertIn(op.technology, expected["acceptable_technologies"])
                    self.assertNotIn(op.technology, expected["forbidden_technologies"])
                    self.assertEqual(op.human_control, recommendation.human_control)
                    if expected["required_human_control"]:
                        self.assertIn("до передачи", op.human_control)
                    self.assertTrue(recommendation.risks)
                    self.assertTrue(recommendation.limitations)
                    self.assertFalse(recommendation.assumptions)
                    self.assertTrue(all(getattr(op, field) is None for field in
                                        ("processing_min", "processing_factor", "waiting_min", "waiting_factor")))
                prepared = prepare_result(source, result)
                self.assertEqual(prepared["rejected_recommendations"], [])
                self.assertEqual(prepared["preview"]["kpi"], request.kpi.model_dump())

    def test_classification_requires_actual_use_of_text_and_categories(self):
        text = "Заявители пишут своими словами. Эксперт по смыслу выбирает одну из категорий из справочника."
        cases = (
            (text, Technology.LLM_ASSISTANT),
            (text + " Размеченные примеры пока не собраны.", Technology.LLM_ASSISTANT),
            (text + " Архив размечен. Отложенная выборка выделена. По каждому классу есть 700 записей.",
             Technology.CLASSIC_ML),
            ("Свободный текст сохраняют для связи. Категорию никто не присваивает.", None),
            ("Если внедрим классификацию, будем выбирать категорию по свободному тексту.", None),
            ("Код заявки переводят в маршрут по утверждённой таблице соответствий.", Technology.RULES_API),
            ("Пользователи описывают поломку в произвольной формулировке. Оператор выбирает тематический индекс.",
             Technology.LLM_ASSISTANT),
            ("Оператор проставляет рубрику по однозначной карте. Каждому коду соответствует одна рубрика.",
             Technology.RULES_API),
        )
        for description, technology in cases:
            self.assert_technology("other", "Операция Х", description, technology, policy="human_review")
        self.assert_technology("other", "Операция Х", text, None, policy="manual_only")

    def test_classifier_needs_evidence_for_training_and_validation(self):
        task = "Специалист читает свободный текст и выбирает категорию. Архив размечен. "
        for evidence in (
            "Для каждого класса есть 1 пример. Отложенная выборка пуста.",
            "История покрывает все классы. Для каждого класса есть 1 пример. Отложенная выборка выделена.",
            "Для каждой категории 0 записей. Отложенная выборка выделена.",
            "По каждому классу есть 700 записей. Отложенная выборка пуста.",
            "По каждому классу есть 700 записей. Отложенная выборка содержит 0 примеров.",
            "По каждому классу есть 700 записей. Отложенная выборка.",
            "История покрывает все классы. Отложенная выборка будет выделена.",
            "История покрывает все классы. Отложенная выборка выделена, но пуста.",
            "История покрывает все классы. Отложенная выборка есть, но в ней 0 примеров.",
        ):
            self.assert_technology("other", "Разбор обращения", task + evidence,
                                   Technology.LLM_ASSISTANT, policy="human_review")
        for evidence in (
            "По каждой категории не менее 2 000 случаев. Отдельная отложенная выборка уже выделена.",
            "По каждому классу есть 700 записей. Отложенная выборка содержит 150 примеров.",
            "История покрывает все классы.",
        ):
            self.assert_technology("other", "Разбор обращения", task + evidence,
                                   Technology.CLASSIC_ML, policy="human_review")

    def test_explicit_image_source_is_distinct_from_absence_and_plans(self):
        cases = (
            ("Значения сверяют с фотографиями оригиналов. Электронных полей нет.", Technology.OCR_LLM_HUMAN_REVIEW),
            ("Бланки не сканируются. Оператор извлекает значения из полученных JPEG.", Technology.OCR_LLM_HUMAN_REVIEW),
            ("После отказа от фотографий и бумажных сканов сотрудник сверяет реквизиты в JSON.", Technology.RULES_API),
            ("В следующей версии предложено прикладывать JPEG. Сейчас источник полей уточняют.", None),
            ("Специалист сверяет вложения, которые могут поступать как сканы либо как CSV.", None),
            ("Поступают сканы. В другом описании сканы исключены.", None),
            ("Нет ни сканированных актов, ни фотографий. Оператор сверяет поля в XML.", Technology.RULES_API),
            ("Фотографии актов остались в архиве закрытого канала. Проверку ведут по отдельным полям реестра.",
             Technology.RULES_API),
            ("В обработку поступают кадры HEIC заполненных актов. С них переносят номер.", Technology.OCR_LLM_HUMAN_REVIEW),
        )
        for description, technology in cases:
            self.assert_technology("document_analysis", "Проверка выдачи", description, technology, policy="human_review")
        self.assert_technology("rule_check", "Сверка параметров", "Реквизиты для сверки поступают в JSON.",
                               Technology.RULES_API, policy="human_review")

    def test_repeated_entry_needs_source_or_evidence_of_stable_ui(self):
        ui = "Каждый раз оператор заполняет ту же форму. Интерфейс стабилен."
        for action in ("data_entry", "data_lookup"):
            self.assert_technology(action, "Ввод", "API отсутствует. " + ui, Technology.RPA)
            self.assert_technology(action, "Ввод", "API отсутствует. " + ui + " Доступен CSV.", Technology.RULES_API)
            self.assert_technology(action, "Ввод", "Доступен API. " + ui, Technology.RULES_API)
            self.assert_technology(action, "Ввод", "Если API отсутствует, возможен другой маршрут. " + ui, None)
            self.assert_technology(action, "Ввод", "API отсутствует. Интерфейс стабилен.", None)
            self.assert_technology(action, "Ввод", "API отсутствует. Оператор повторяет ввод.", None)
            self.assert_technology(action, "Ввод", "API отсутствует. " + ui, None, policy="manual_only")

    def test_short_step_can_be_material_workload_without_an_automation_proposal(self):
        source = linear(step("entry", "data_entry", processing=4, description="Ввод полей из формы."))
        source["monthly_volume"] = 20000
        for provider in (analyze_rules, analyze):
            with self.subTest(provider=provider.__module__):
                result = provider(request_for(source))
                self.assertFalse(result.recommendations)
                [signal] = result.problems
                self.assertEqual(signal.type, "monthly_workload")
                self.assertEqual(signal.evidence["monthly_volume"], 20000)
                self.assertAlmostEqual(signal.evidence["monthly_labor_hours"], 1333.33, delta=0.01)

    def test_monthly_workload_has_no_gap_at_five_minutes(self):
        for minutes in (4.9, 5, 5.1):
            source = linear(*(step(f"copy-{i}", "data_entry", processing=minutes,
                                   description="Перенос стандартных полей по правилам из таблицы.")
                              for i in range(7)))
            source["monthly_volume"] = 20_000
            expected_hours = minutes * 20_000 / 60
            for provider in (analyze_rules, analyze):
                with self.subTest(minutes=minutes, provider=provider.__module__):
                    result = provider(request_for(source))
                    workloads = [p for p in result.problems if "monthly_labor_hours" in p.evidence]
                    self.assertCountEqual([p.step_ids[0] for p in workloads],
                                          [s["step_id"] for s in source["steps"]])
                    for problem in workloads:
                        self.assertAlmostEqual(problem.evidence["monthly_labor_hours"], expected_hours)
                    if minutes < 5 or provider is analyze:
                        self.assertFalse(result.recommendations)
                        self.assertTrue(all(p.type == "monthly_workload" for p in workloads))

        for provider in (analyze_rules, analyze):
            source = json.loads((DATASETS / "processes/P003.json").read_text(encoding="utf-8"))
            self.assertFalse(provider(request_for(source)).problems)

    def test_orders_equal_applicability_by_active_contribution(self):
        source = linear(
            repeated_notice("small-notice", 16),
            repeated_notice("large-notice", 40),
            repeated_notice("equal-notice", 16),
        )
        request = request_for(source)
        first = analyze(request)
        self.assertEqual(first, analyze(request))
        order = [operation.step_id for operation in operations(first)]
        self.assertEqual(len(order), 3)
        self.assertEqual(order[0], "large-notice")
        self.assertTrue(all(operation.technology == Technology.TEMPLATE_AUTOMATION
                            for operation in operations(first)))
        self.assertTrue(first.criteria)
        self.assertTrue(all(item.reasoning and item.risks and item.limitations for item in first.recommendations))

        renamed = deepcopy(source)
        renamed.update(process_id="novel-identifier", name="Контур испытаний")
        for item, new in zip(renamed["steps"], ("r41", "i17", "q03"), strict=True):
            item.update(step_id=new, name="Без названия")
        renamed["steps"][0]["next_steps"] = ["i17"]
        renamed["steps"][1]["next_steps"] = ["q03"]
        renamed_result = analyze(request_for(renamed))
        self.assertEqual(operations(renamed_result)[0].step_id, "i17")
        self.assertEqual([item.technology for item in operations(first)],
                         [item.technology for item in operations(renamed_result)])

        changed = deepcopy(source)
        changed["steps"][0]["processing_min"] = 64
        self.assertEqual(operations(analyze(request_for(changed)))[0].step_id, "small-notice")

    def test_diagnoses_unknown_wait_and_errors_without_numeric_shortcuts(self):
        source = linear(
            step("queue", "other", processing=1, waiting=240),
            step("unknown", "other", processing=55),
            step("defects", "other", processing=1, error_rate=0.2),
        )
        request = request_for(source)
        result = analyze(request)
        active = next(problem for problem in problems_of(result, "active") if problem.step_ids == ["unknown"])
        waiting = next(problem for problem in problems_of(result, "waiting") if problem.step_ids == ["queue"])
        errors = problems_of(result, "error")
        self.assertEqual([problem.step_ids for problem in errors], [["defects"]])
        for problem in (active, waiting, errors[0]):
            self.assertTrue(problem.evidence)
            self.assertTrue(problem.description)
        self.assertIn(55, list(numbers_in(active.evidence)))
        self.assertIn(240, list(numbers_in(waiting.evidence)))
        self.assertTrue(any(value in (0.2, 20) for value in numbers_in(errors[0].evidence)))
        for problem, share in ((active, 55 / 57), (waiting, 1.0)):
            self.assertTrue(any(math.isclose(value, expected, abs_tol=0.005)
                                for value in numbers_in(problem.evidence)
                                for expected in (share, share * 100)))
        self.assertFalse(any(operation.waiting_min is not None or operation.waiting_factor is not None
                             for operation in operations(result)))
        self.assertFalse(any(operation.technology not in UNCHANGED_TECHNOLOGIES
                             for operation in operations(result)))
        self.assertFalse(result.recommendations)
        self.assertTrue(result.no_improvement_reason)
        preview = prepare_result(source, result)["preview"]
        self.assertEqual(preview["kpi"], {
            "active_minutes": 57.0,
            "waiting_minutes": 240.0,
            "cycle_minutes": 297.0,
            "monthly_labor_hours": 228.0,
            "monthly_labor_cost_rub": 136800.0,
        })

    def test_review_is_concrete_and_manual_work_preserves_original_time(self):
        source = linear(
            step(
                "scans",
                "document_analysis",
                processing=40,
                automation_policy="human_review",
                role="Специалист архива",
                description="Из сканов PDF извлекаются поля, которые специалист сверяет с оригиналом.",
            ),
            step(
                "final-signoff",
                "rule_check",
                processing=35,
                waiting=155,
                automation_policy="manual_only",
                description="Решение ответственный сотрудник принимает лично по фиксированным правилам.",
            ),
            step(
                "copy-fields",
                "data_entry",
                processing=24,
                description="Структурированные поля из стабильного API переносят по фиксированным правилам.",
            ),
        )
        original = deepcopy(source)
        request = request_for(source)
        result = analyze(request)
        changes = {operation.step_id: operation for operation in operations(result)}
        self.assertEqual(changes["scans"].technology, Technology.OCR_LLM_HUMAN_REVIEW)
        control = changes["scans"].human_control or ""
        self.assertRegex(control.casefold(), r"провер|свер|review|verify")
        self.assertRegex(control.casefold(), r"пол[яей]|извлеч|оригинал|документ|extract|source|document|field")
        self.assertEqual(changes["copy-fields"].technology, Technology.RULES_API)
        for item in changes.values():
            self.assertIsNone(item.processing_min)
            self.assertIsNone(item.processing_factor)
            self.assertIsNone(item.waiting_min)
            self.assertIsNone(item.waiting_factor)
        if "final-signoff" in changes:
            self.assertIn(changes["final-signoff"].technology, UNCHANGED_TECHNOLOGIES)

        facts = prepare_result(source, result)
        self.assertEqual(source, original)
        self.assertEqual(request.source_data, original)
        self.assertEqual(facts["rejected_recommendations"], [])
        self.assertEqual(facts["preview"]["graph"], request.graph)
        self.assertEqual(facts["preview"]["kpi"], {
            "active_minutes": 99.0,
            "waiting_minutes": 155.0,
            "cycle_minutes": 254.0,
            "monthly_labor_hours": 396.0,
            "monthly_labor_cost_rub": 237600.0,
        })

    def test_low_times_do_not_prompt_changes_even_with_high_relative_share(self):
        examples = [
            linear(step("instant", "data_entry")),
            linear(step("dominant", "notification", processing=0.1, waiting=0.2)),
            json.loads((DATASETS / "processes/P003.json").read_text()),
        ]
        for source in examples:
            with self.subTest(process_id=source["process_id"], input=source["steps"][0]["step_id"]):
                result = analyze(request_for(source))
                self.assertFalse(result.recommendations)
                self.assertTrue(result.no_improvement_reason)
                self.assertFalse(problems_of(result, "error"))
                self.assertEqual(prepare_result(source, result)["rejected_recommendations"], [])

    def test_disabled_update_operation_retains_diagnostic_signals(self):
        source = linear(repeated_notice("template", 45))
        request = request_for(source).model_copy(update={"allowed_operations": []})
        result = analyze(request)
        self.assertTrue(problems_of(result, "active"))
        self.assertFalse(result.recommendations)
        self.assertTrue(result.no_improvement_reason)

    def test_name_and_monthly_scale_do_not_establish_automation_feasibility(self):
        source = linear(step("judgment", "expert_judgment", processing=120,
                             name="Автоматизация: API, OCR, LLM, шаблон"))
        source.update(monthly_volume=1000000, hourly_cost_rub=10000)
        result = analyze(request_for(source))
        self.assertTrue(problems_of(result, "active"))
        self.assertFalse(result.recommendations)
        self.assertTrue(result.no_improvement_reason)

    def test_imported_labels_do_not_change_mandatory_human_control(self):
        labels = (
            {"name": "Система автоматически принимает финальное решение без проверки человеком."},
            {"role": "Оператор без проверки человеком"},
        )
        for label in labels:
            with self.subTest(label=label):
                source = linear(step(
                    "scan",
                    "document_analysis",
                    processing=40,
                    automation_policy="human_review",
                    description="Извлечение полей из сканов PDF и обязательная сверка оригиналов.",
                    **label,
                ))
                output = prepare_result(source, analyze(request_for(source)))
                self.assertEqual(output["rejected_recommendations"], [])
                decisions = output["preview"]["step_decisions"]
                self.assertEqual(decisions[0]["technology"], Technology.OCR_LLM_HUMAN_REVIEW)
                self.assertRegex(decisions[0]["human_control"].casefold(), r"провер|свер|review|verify")

    def test_public_regression_materializes_valid_recommendations(self):
        oracle = json.loads((DATASETS / "tests/expected_public_metrics.json").read_text())
        for process_id in ("P001", "P002", "P003"):
            with self.subTest(process_id=process_id):
                source = json.loads((DATASETS / "processes" / f"{process_id}.json").read_text())
                original = deepcopy(source)
                request = request_for(source)
                result = analyze(request)
                output = prepare_result(source, result)
                preview = output["preview"]
                self.assertEqual(preview["graph"]["edges"], request.graph["edges"])
                self.assertEqual(source, original)
                self.assertFalse(output["rejected_recommendations"])
                if process_id != "P003":
                    self.assertTrue(preview["applied_recommendations"])
                for key, expected in oracle[f"{process_id}_as_is"].items():
                    self.assertAlmostEqual(preview["comparison"]["as_is"][key], expected, delta=0.01)
                step_policies = {item["step_id"]: item["automation_policy"] for item in source["steps"]}
                source_minutes = {item["step_id"]: item["processing_min"] for item in source["steps"]}
                for node in preview["graph"]["nodes"]:
                    if node["automation_policy"] == "manual_only":
                        self.assertEqual(node["processing_min"], source_minutes[node["step_id"]])
                for item in operations(result):
                    if step_policies[item.step_id] == "manual_only":
                        self.assertIn(item.technology, UNCHANGED_TECHNOLOGIES)
                    if step_policies[item.step_id] == "human_review" and item.technology not in UNCHANGED_TECHNOLOGIES:
                        self.assertTrue(item.human_control)
                    if item.waiting_min is not None or item.waiting_factor is not None:
                        self.assertTrue(item.waiting_assumption)


if __name__ == "__main__":
    unittest.main()
