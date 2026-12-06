import json
import unittest

from app.domain.services.graph_patch import apply_overrides
from app.domain.services.validation import DATASETS, DomainError


class QueueAssumptions(unittest.TestCase):
    def setUp(self):
        self.source = json.loads((DATASETS / "processes/P001.json").read_bytes())
        official = json.loads((DATASETS / "scenario_P001_to_be.json").read_bytes())
        self.edit = next(item for item in official["step_overrides"] if item["step_id"] == "s2")
        self.edit.pop("waiting_factor", None)

    def test_faster_processing_alone_does_not_shorten_a_queue(self):
        for reason in ("Сверка идёт быстрее, поэтому очередь сократится.",
                       "Сверка идёт быстрее, поэтому очередь сократится. В более раннее окно отправки не попадаем.",
                       "Ожидание сокращается, так как сверка идёт быстрее."):
            with self.subTest(reason=reason), self.assertRaises(DomainError) as error:
                apply_overrides(self.source, [self.edit | {"waiting_min": 30, "waiting_assumption": reason}])
            self.assertEqual(error.exception.code, "WAITING_ASSUMPTION_REQUIRED")

    def test_scheduling_explains_independent_changes(self):
        for reason in ("Очередь будем разбирать каждый час вместо раза в смену.",
                       "Сверка идёт быстрее, поэтому заявка попадает в более раннее окно отправки и ожидание сокращается."):
            with self.subTest(reason=reason):
                graph, _ = apply_overrides(self.source, [self.edit | {"waiting_min": 30, "waiting_assumption": reason}])
                self.assertEqual(next(s["waiting_min"] for s in graph["nodes"] if s["step_id"] == "s2"), 30)
