import json
import unittest

from app.domain.services.scenario import materialize
from app.domain.services.validation import DATASETS, DomainError


class HumanReview(unittest.TestCase):
    def setUp(self):
        self.source = json.loads((DATASETS / "processes/P001.json").read_bytes())
        self.scenario = json.loads((DATASETS / "scenario_P001_to_be.json").read_bytes())
        self.edit = next(item for item in self.scenario["step_overrides"] if item["step_id"] == "s2")

    def test_preparation_can_be_automatic_with_explicit_signoff(self):
        self.edit["rationale"] = "Поля заполняются без участия оператора. Итог проверяет и подтверждает специалист."
        self.edit["human_control"] = "Ответственный специалист сверяет поля и утверждает передачу."
        self.assertEqual(materialize(self.source, self.scenario, [])["kpi"]["cycle_minutes"], 248)
        self.edit["human_control"] = "Поля предзаполняются. Передача без подтверждения невозможна."
        self.assertEqual(materialize(self.source, self.scenario, [])["kpi"]["cycle_minutes"], 248)

    def test_placeholder_and_automatic_approval_require_clarification(self):
        for control in ("Уточним на пилоте.", "Поля заполняются автоматически, итог утверждает система.",
                        "Готовый результат передаётся без проверки.", "Поля заполняются без участия оператора.",
                        "Оператор сверяет значения. Финальное решение система принимает сама.", "Погода хорошая."):
            with self.subTest(control=control), self.assertRaises(DomainError) as error:
                self.edit["human_control"] = control
                materialize(self.source, self.scenario, [])
            self.assertEqual(error.exception.code, "HUMAN_REVIEW_REQUIRED")
