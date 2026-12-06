import json
import unittest
from copy import deepcopy
from datetime import datetime, timezone
from uuid import UUID

from app.application.analyses import prepare_request, prepare_result
from app.application.scenarios import edited_scenario
from app.domain.entities.records import ProcessSnapshot, ScenarioSnapshot
from app.domain.services.calculator import calculate, parameters
from app.domain.services.graph_validator import validate_process
from app.domain.services.scenario import materialize
from app.domain.services.validation import DATASETS
from app.ml import analyze


class ExplicitAssumptions(unittest.TestCase):
    def setUp(self):
        self.source = json.loads((DATASETS / "processes/P001.json").read_text(encoding="utf-8"))

    def test_accepting_technologies_preserves_times_until_the_analyst_edits_them(self):
        source = self.source
        original = deepcopy(source)
        process = ProcessSnapshot(UUID(int=1), source["name"], source, validate_process(source),
                                  calculate(source["steps"], parameters(source)))
        result = prepare_result(source, analyze(prepare_request(process, [])))
        self.assertEqual(result["rejected_recommendations"], [])
        view = result["preview"]
        self.assertTrue(view["applied_recommendations"])
        self.assertEqual(view["assumptions"], [])
        self.assertEqual(view["comparison"]["as_is"], view["comparison"]["to_be"])
        self.assertEqual(view["comparison"]["delta"]["gross_labor_saving_rub_per_month"], 0)

        scenario = ScenarioSnapshot(UUID(int=2), process.id, UUID(int=3), "Pilot", "PARAMETRIC",
                                    view["parameters"], view["applied_recommendations"], view["kpi"],
                                    datetime.now(timezone.utc))
        overrides = deepcopy(scenario.parameters["step_overrides"])
        documents = next(item for item in overrides if item["step_id"] == "s2")
        documents.update(processing_min=15, processing_assumption="Измерено время ручной сверки в пилоте.")
        active = edited_scenario(scenario, source, {"step_overrides": overrides})
        self.assertEqual(active["kpi"]["cycle_minutes"], 310)
        self.assertEqual(active["comparison"]["delta"]["monthly_labor_hours_saved"], 50)
        self.assertEqual(active["comparison"]["delta"]["gross_labor_saving_rub_per_month"], 60_000)
        self.assertEqual(active["assumptions"][0]["origin"], "user")
        self.assertEqual(active["applied_recommendations"], scenario.applied_recommendations)

        documents.update(waiting_min=30, waiting_assumption="Ежечасный разбор очереди заявок.")
        queue = edited_scenario(scenario, source, {"step_overrides": overrides})
        self.assertEqual(queue["kpi"]["cycle_minutes"], 300)
        self.assertEqual(queue["comparison"]["delta"]["gross_labor_saving_rub_per_month"], 60_000)
        self.assertEqual(source, original)
        documents["technology"] = "manual"
        changed = edited_scenario(scenario, source, {"step_overrides": overrides})
        remaining = {step for recommendation in changed["applied_recommendations"] for step in recommendation["step_ids"]}
        self.assertNotIn("s2", remaining)
        self.assertIn("s1", remaining)

    def test_imported_organizer_assumptions_are_applied(self):
        official = json.loads((DATASETS / "scenario_P001_to_be.json").read_text(encoding="utf-8"))
        imported = materialize(self.source, official, [])
        self.assertEqual(imported["kpi"]["cycle_minutes"], 248)
        self.assertEqual(imported["comparison"]["delta"]["gross_labor_saving_rub_per_month"], 520_000)
