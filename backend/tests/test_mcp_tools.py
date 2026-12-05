import unittest
from copy import deepcopy
from dataclasses import replace
from uuid import uuid4

from app.application.scenarios import preview_scenario
from app.infrastructure.chat.mcp_tools import open_process_tools
from backend.tests.mcp_fixtures import ProcessMCPFixture


class ProcessMCPTests(ProcessMCPFixture, unittest.IsolatedAsyncioTestCase):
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
