import unittest
from unittest.mock import Mock
from uuid import uuid4

from app.application.analyses import source_signals
from app.domain.entities.records import AnalysisRecord


class SourceSignals(unittest.TestCase):
    def test_only_problems_of_the_requested_process_are_returned(self):
        first, second = uuid4(), uuid4()
        problem = {"id": "p1", "step_ids": ["s2"]}
        job = AnalysisRecord(uuid4(), first, "COMPLETED", {
            "analysis": {"problems": [problem], "recommendations": [{"id": "r1"}]}
        }, None)
        store = Mock()
        store.latest_completed_analysis.side_effect = {first: job, second: None}.get
        self.assertEqual(source_signals(store, first), [problem])
        self.assertIsNone(source_signals(store, second))
        self.assertEqual(store.get_process.call_count, 2)
