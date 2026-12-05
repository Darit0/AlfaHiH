"""Saved process, analysis and scenario for the in-process MCP tests."""

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.application.chat import prepare_chat
from app.domain.entities.records import AnalysisRecord, ProcessSnapshot, ScenarioSnapshot
from app.domain.services.calculator import calculate, parameters
from app.domain.services.graph_validator import validate_process
from app.domain.services.scenario import materialize
from app.schemas import AnalysisRequest
from ml.analysis.rules import analyze


DATASETS = Path(__file__).resolve().parents[2] / "datasets"


class SavedRecords:
    def __init__(self) -> None:
        source = json.loads((DATASETS / "processes/P001.json").read_text())
        scenario = json.loads((DATASETS / "scenario_P001_to_be.json").read_text())
        graph = validate_process(source)
        kpi = calculate(source["steps"], parameters(source))
        self.process = ProcessSnapshot(uuid4(), source["name"], source, graph, kpi)
        analysis = analyze(AnalysisRequest(source_data=source, graph=graph, kpi=kpi, constraints={}))
        self.analysis = AnalysisRecord(
            uuid4(), self.process.id, "COMPLETED", {"analysis": analysis.model_dump(mode="json", exclude_none=True)},
            None,
        )
        self.scenario = ScenarioSnapshot(
            uuid4(), self.process.id, self.analysis.id, scenario["name"], "PARAMETRIC",
            scenario, [], materialize(source, scenario, [])["kpi"], datetime.now(timezone.utc),
        )

    def get_process(self, process_id):
        if process_id != self.process.id:
            raise AssertionError("Unexpected process scope")
        return self.process

    def get_analysis(self, analysis_id):
        if analysis_id != self.analysis.id:
            raise AssertionError("Unexpected analysis scope")
        return self.analysis

    def latest_completed_analysis(self, process_id):
        if process_id != self.process.id:
            raise AssertionError("Unexpected process scope")
        return self.analysis

    def get_scenario(self, scenario_id, *, lock=False):
        if scenario_id != self.scenario.id or lock:
            raise AssertionError("Unexpected scenario scope or attempted write lock")
        return self.scenario


class ProcessMCPFixture:
    def setUp(self) -> None:
        self.records = SavedRecords()
        self.args = {
            "step_id": "s2", "processing_min": 15,
            "processing_assumption": "Гипотеза для пилота. Специалист сверяет документы и замеряет длительность.",
        }

    def context(self, include_scenario=True):
        return prepare_chat(
            self.records, self.records.process.id, self.records.scenario.id if include_scenario else None,
            None, "Данные шага s2", [],
        )
