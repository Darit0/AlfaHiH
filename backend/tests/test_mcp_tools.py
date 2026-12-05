import json
import os
import unittest
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from app.application.chat import prepare_chat
from app.application.scenarios import preview_scenario
from app.domain.entities.records import AnalysisRecord, ProcessSnapshot, ScenarioSnapshot
from app.domain.services.calculator import calculate, parameters
from app.domain.services.graph_validator import validate_process
from app.domain.services.scenario import materialize
from app.infrastructure.analysis.rules import analyze
from app.infrastructure.chat.mcp_tools import open_process_tools
from app.infrastructure.chat.process_assistant import chat
from app.schemas import AnalysisRequest, ChatMessage, ChatStepUpdate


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


class ProcessMCPTests(unittest.IsolatedAsyncioTestCase):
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

    async def expect_error(self, session, name, args, code) -> None:
        result = await session.call_tool(name, args)
        self.assertTrue(result.isError)
        self.assertEqual(result.structuredContent["error"]["code"], code)

    async def test_discovers_and_calls_scoped_tools(self) -> None:
        async with open_process_tools(self.context()) as session:
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            self.assertEqual(set(tools), {"get_kpi", "get_step", "get_recommendations", "preview_step_update"})
            self.assertTrue(all(tool.annotations.readOnlyHint for tool in tools.values()))
            self.assertEqual(set(tools["preview_step_update"].inputSchema["required"]), set(self.args))
            self.assertEqual(tools["get_kpi"].inputSchema["properties"], {})

            result = await session.call_tool("get_step", {"step_id": "s2"})
            self.assertFalse(result.isError)
            result = result.structuredContent
            self.assertEqual(result["as_is"]["processing_min"], 18)
            self.assertEqual(result["to_be"]["processing_min"], 8)
            self.assertEqual(result["as_is"]["automation_policy"], "human_review")
            self.assertTrue(result["decision"]["human_control"])

            kpi = await session.call_tool("get_kpi", {})
            self.assertFalse(kpi.isError)
            self.assertEqual(kpi.structuredContent["original_kpi"]["cycle_minutes"], 313)
            self.assertEqual(kpi.structuredContent["comparison"]["to_be"]["cycle_minutes"], 248)
            self.assertEqual(kpi.structuredContent["units"]["cycle_minutes"], "min/case")

            recommendations = await session.call_tool("get_recommendations", {"step_id": "s2"})
            self.assertFalse(recommendations.isError)
            result = recommendations.structuredContent
            self.assertTrue(result["recommendations"])
            problem_ids = {problem["id"] for problem in result["problems"]}
            for recommendation in result["recommendations"]:
                self.assertLessEqual(set(recommendation["problem_ids"]), problem_ids)

            await self.expect_error(session, "get_step", {"step_id": "foreign"}, "UNKNOWN_STEP")
            await self.expect_error(session, "get_kpi", {"process_id": str(uuid4())}, "INVALID_TOOL_ARGUMENTS")

    async def test_previews_one_metric_via_backend_without_writes(self) -> None:
        saved = self.records.scenario
        # Verify replacement of a saved factor with a direct value under changed comparison conditions.
        override = saved.parameters["step_overrides"][1]
        override.pop("processing_min")
        override["processing_factor"] = 0.5
        saved.parameters["comparison_context"] = {"monthly_volume": 600, "hourly_cost_rub": 900}
        original_process = deepcopy(self.records.process)
        original_scenario = deepcopy(saved)
        async with open_process_tools(self.context()) as session:
            result = await session.call_tool("preview_step_update", self.args)
            self.assertFalse(result.isError, result.structuredContent)
            preview = result.structuredContent
            self.assertEqual(preview["scenario_id"], str(saved.id))
            self.assertEqual(preview["before"], 9)
            self.assertEqual(preview["after"], 15)
            self.assertEqual(preview["assumption"], self.args["processing_assumption"])
            self.assertEqual(preview["comparison"]["to_be"]["active_minutes"], 49)
            self.assertEqual(preview["comparison"]["to_be"]["waiting_minutes"], 206)
            self.assertEqual(preview["comparison"]["to_be"]["cycle_minutes"], 255)
            self.assertEqual(preview["comparison"]["to_be"]["monthly_labor_cost_rub"], 441000)

            expected_overrides = deepcopy(saved.parameters["step_overrides"])
            expected_overrides[1].pop("processing_factor")
            expected_overrides[1].update(processing_min=15, processing_assumption=self.args["processing_assumption"])
            expected = preview_scenario(self.records, saved.id, {"step_overrides": expected_overrides})
            self.assertEqual(preview["comparison"], expected["comparison"])
            result = await session.call_tool("get_step", {"step_id": "s2"})
            self.assertEqual(result.structuredContent["to_be"]["processing_min"], 9)
        self.assertEqual(self.records.process, original_process)
        self.assertEqual(self.records.scenario, original_scenario)

    async def test_assistant_returns_completed_reply_and_candidate_from_real_mcp_preview(self) -> None:
        context = self.context().model_copy(update={
            "supports_proposals": True,
            "message": f"Обоснование: {self.args['processing_assumption']}",
            "history": [ChatMessage(role="user", content="Поставь s2 15 минут активной работы.")],
        })
        transport_calls = []

        async def mock_request(_api_key, payload, _client):
            messages = payload["messages"]
            transport_calls.append(messages[-1]["role"])
            if messages[-1]["role"] == "user":
                self.assertEqual(messages[-1]["content"],
                                 f"Поставь s2 15 минут активной работы.\nГипотеза: {self.args['processing_assumption']}")
                tools = {item["function"]["name"] for item in payload["tools"]}
                self.assertIn("preview_step_update", tools)
                return {"choices": [{"finish_reason": "tool_calls", "message": {
                    "role": "assistant", "tool_calls": [
                        {"id": "test-preview", "type": "function", "function": {
                            "name": "preview_step_update",
                            "arguments": json.dumps(self.args | {"processing_assumption": "Generated by the model"}),
                        }},
                    ],
                }}]}
            result = json.loads(messages[-1]["content"])
            self.assertEqual(result["comparison"]["to_be"]["cycle_minutes"], 255)
            self.assertNotIn("scenario_id", result)
            return {"choices": [{"finish_reason": "stop", "message": {
                "role": "assistant", "content": "Предпросмотр готов.",
            }}]}

        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key",
                                     "OPENROUTER_ALLOWED_PROCESS_IDS": str(context.process_id)}):
            with patch("app.infrastructure.chat.openrouter._request", side_effect=mock_request):
                result = [fragment async for fragment in chat(context)]

        self.assertEqual(transport_calls, ["user", "tool"])
        self.assertIn("подтвердите правку", result[0])
        self.assertEqual(result[1:], [ChatStepUpdate.model_validate(self.args)])

    async def test_assistant_asks_for_missing_justification_without_calling_model(self) -> None:
        context = self.context().model_copy(update={
            "supports_proposals": True,
            "message": "Поставь s2 12 минут активной работы.",
        })
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key",
                                     "OPENROUTER_ALLOWED_PROCESS_IDS": str(context.process_id)}):
            with patch("app.infrastructure.chat.openrouter._request") as request:
                result = [fragment async for fragment in chat(context)]

        request.assert_not_called()
        self.assertEqual(len(result), 1)
        self.assertIn("своё обоснование", result[0])

    async def test_assistant_keeps_questions_about_changes_in_read_mode(self) -> None:
        context = self.context().model_copy(update={
            "supports_proposals": True,
            "message": "Что изменилось на s2 после пилота?",
        })

        async def mock_request(_api_key, payload, _client):
            names = {item["function"]["name"] for item in payload["tools"]}
            self.assertIn("get_step", names)
            self.assertNotIn("preview_step_update", names)
            return {"choices": [{"finish_reason": "stop", "message": {
                "role": "assistant", "content": "Могу прочитать сохранённый результат.",
            }}]}

        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key",
                                     "OPENROUTER_ALLOWED_PROCESS_IDS": str(context.process_id)}):
            with patch("app.infrastructure.chat.openrouter._request", side_effect=mock_request):
                result = [fragment async for fragment in chat(context)]

        self.assertEqual(result, ["Могу прочитать сохранённый результат."])

    async def test_rejects_bad_preview_and_foreign_host_scope(self) -> None:
        saved = self.records.scenario
        async with open_process_tools(self.context()) as session:
            for changes, code in (
                ({"step_id": "s4"}, "MANUAL_TIME_FIXED"),
                ({"step_id": "s999"}, "UNKNOWN_STEP"),
                ({"processing_min": 8}, "CHAT_NO_CHANGE"),
                ({"scenario_id": str(uuid4())}, "INVALID_TOOL_ARGUMENTS"),
                ({"waiting_min": 1}, "INVALID_TOOL_ARGUMENTS"),
                ({"processing_min": -1}, "INVALID_TOOL_ARGUMENTS"),
                ({"processing_min": "15"}, "INVALID_TOOL_ARGUMENTS"),
                ({"processing_min": True}, "INVALID_TOOL_ARGUMENTS"),
                ({"processing_assumption": "  "}, "INVALID_TOOL_ARGUMENTS"),
            ):
                with self.subTest(changes=changes):
                    await self.expect_error(session, "preview_step_update", self.args | changes, code)

        for field in ("id", "process_id"):
            foreign = self.context()
            foreign.scenario._saved = replace(saved, **{field: uuid4()})
            async with open_process_tools(foreign) as session:
                await self.expect_error(session, "preview_step_update", self.args, "SCENARIO_PROCESS_MISMATCH")
        async with open_process_tools(self.context(include_scenario=False)) as session:
            await self.expect_error(session, "preview_step_update", self.args, "CHAT_SCENARIO_REQUIRED")
            result = await session.call_tool("get_kpi", {})
            self.assertFalse(result.isError)
            self.assertIsNone(result.structuredContent["comparison"])


if __name__ == "__main__":
    unittest.main()
