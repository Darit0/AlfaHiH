import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx

from app.infrastructure.chat import openrouter
from app.schemas import ChatMessage, ChatRequest, ChatScenario, KPIParameters, KPIResult


KPI = KPIResult(
    active_minutes=30,
    waiting_minutes=25,
    cycle_minutes=55,
    monthly_labor_hours=500,
    monthly_labor_cost_rub=500_000,
)
TOOLS = [
    openrouter.ToolDefinition("get_step", "Read a step.", {"type": "object"}),
    openrouter.ToolDefinition("preview_step_update", "Preview processing time.", {"type": "object"}),
]


def context() -> ChatRequest:
    return ChatRequest(
        process_id=uuid4(),
        source_data={
            "name": "Учебный процесс",
            "steps": [
                {"step_id": "s2", "name": "Проверка", "processing_min": 30, "waiting_min": 25,
                 "description": "Unrequested source description"},
            ],
        },
        original_kpi=KPI,
        scenario=ChatScenario(
            id=uuid4(),
            name="Учебный сценарий",
            steps=[{"step_id": "s2", "name": "Проверка", "processing_min": 30, "waiting_min": 25}],
            comparison_context=KPIParameters(monthly_volume=1000, hourly_cost_rub=1000),
            as_is_kpi=KPI,
            to_be_kpi=KPI,
            delta={},
            step_decisions=[],
            assumptions=[],
        ),
        analysis_id=None,
        analysis=None,
        message="Поставь S2 15 минут активной работы, гипотеза — заранее заполненный шаблон.",
        history=[ChatMessage(role="user", content=f"Учебный вопрос {index}.") for index in range(10)],
    )


def completion(*, finish_reason="stop", **message):
    return {"choices": [{"finish_reason": finish_reason, "message": {"role": "assistant", **message}}]}


def function(call_id: str, name: str, **arguments):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)},
    }


class OpenRouterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.context = context()
        self.call_tool = AsyncMock(return_value={"before": 30, "after": 15})
        settings = patch.dict("os.environ", {
            "OPENROUTER_API_KEY": "test-key",
            "OPENROUTER_ALLOWED_PROCESS_IDS": str(self.context.process_id),
        }, clear=True)
        settings.start()
        self.addCleanup(settings.stop)

    async def answer(self):
        return await openrouter.answer_openrouter(self.context, tools=TOOLS, call_tool=self.call_tool)

    async def test_real_model_name_and_tool_transcript(self):
        call = function(
            "preview-1", "preview_step_update", step_id="s2", processing_min=15,
            processing_assumption="заранее заполненный шаблон",
        )
        reasoning = [{"type": "reasoning.encrypted", "data": "abc"}]
        with patch.object(openrouter, "_request", side_effect=[
            completion(finish_reason="tool_calls", content=None, tool_calls=[call], reasoning_details=reasoning),
            completion(content="Готов предпросмотр. Проверьте карточку."),
        ]) as request:
            answer = await self.answer()
        self.assertEqual(openrouter.ChatAnswer("Готов предпросмотр. Проверьте карточку.", "openrouter"), answer)
        self.call_tool.assert_awaited_once_with(
            "preview_step_update", {"step_id": "s2", "processing_min": 15,
                                    "processing_assumption": "заранее заполненный шаблон"},
        )
        first_payload = request.call_args_list[0].args[1]
        second_payload = request.call_args_list[1].args[1]
        for payload in (first_payload, second_payload):
            self.assertEqual("nvidia/nemotron-3.5-super-vl:free", payload["model"])
            self.assertNotIn("models", payload)
            self.assertFalse(payload["stream"])
        self.assertEqual("preview-1", second_payload["messages"][-1]["tool_call_id"])
        self.assertEqual(reasoning, second_payload["messages"][-2]["reasoning_details"])
        self.assertEqual({"before": 30, "after": 15}, json.loads(second_payload["messages"][-1]["content"]))
        self.assertEqual(first_payload["tools"], second_payload["tools"])
        self.assertEqual("none", second_payload["tool_choice"])
        outbound = json.dumps(first_payload, ensure_ascii=False)
        self.assertNotIn("Unrequested source description", outbound)
        self.assertNotIn("Учебный вопрос 0.", outbound)
        self.assertIn("Учебный вопрос 2.", outbound)
        self.assertNotIn(str(self.context.process_id), outbound)

    async def test_missing_key_and_missing_process_authorization_are_local(self):
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": ""}), patch.object(openrouter, "_request") as request:
            answer = await self.answer()
        self.assertEqual("rules", answer.mode)
        self.assertIn("ключ", answer.text)
        self.assertIn("ручной редактор", answer.text)
        request.assert_not_called()
        with patch.dict("os.environ", {"OPENROUTER_ALLOWED_PROCESS_IDS": str(uuid4())}):
            with patch.object(openrouter, "_request") as request:
                answer = await self.answer()
        self.assertEqual("rules", answer.mode)
        self.assertIn("процесса", answer.text)
        request.assert_not_called()

    async def test_unknown_tool_and_duplicate_preview_cannot_reach_host(self):
        calls = [
            function("outside", "write_file", file="any"),
            function("first", "preview_step_update", step_id="s2"),
            function("next", "preview_step_update", step_id="s2"),
        ]
        with patch.object(openrouter, "_request", side_effect=[
            completion(finish_reason="tool_calls", tool_calls=calls),
            completion(content="Карточка готова."),
        ]) as request:
            answer = await self.answer()
        self.assertEqual("openrouter", answer.mode)
        self.call_tool.assert_awaited_once_with("preview_step_update", {"step_id": "s2"})
        messages = request.call_args.args[1]["messages"]
        self.assertEqual("UNKNOWN_TOOL", json.loads(messages[-3]["content"])["error"]["code"])
        self.assertEqual("PREVIEW_LIMIT", json.loads(messages[-1]["content"])["error"]["code"])

    async def test_rejects_repeated_call_ids_and_over_budget(self):
        calls = [function("repeat", "get_step")] * 2
        over_limit = [function(str(index), "get_step") for index in range(openrouter.MAX_TOOL_CALLS + 1)]
        for pending in (calls, over_limit):
            with self.subTest(pending=pending), patch.object(
                openrouter, "_request", return_value=completion(finish_reason="tool_calls", tool_calls=pending),
            ) as request:
                answer = await self.answer()
            self.assertEqual("rules", answer.mode)
            request.assert_called_once()
        self.call_tool.assert_not_awaited()

    async def test_model_and_total_tool_budgets_span_rounds(self):
        batches = [
            completion(finish_reason="tool_calls", tool_calls=[
                function("one", "get_step"), function("two", "get_step"), function("three", "get_step"),
            ]),
            completion(finish_reason="tool_calls", tool_calls=[function("four", "get_step")]),
            completion(finish_reason="tool_calls", tool_calls=[function("five", "get_step")]),
        ]
        with patch.object(openrouter, "_request", side_effect=batches) as request:
            answer = await self.answer()
        self.assertEqual(openrouter.MAX_MODEL_CALLS, request.await_count)
        self.assertEqual(openrouter.MAX_TOOL_CALLS, self.call_tool.await_count)
        self.assertEqual("none", request.call_args.args[1]["tool_choice"])
        self.assertEqual("rules", answer.mode)

    async def test_incomplete_response_never_mixes_text_with_fallback(self):
        with patch.object(openrouter, "_request", return_value=completion(
            finish_reason="length", content="Частичный текст модели",
        )):
            answer = await self.answer()
        self.assertEqual("rules", answer.mode)
        self.assertNotIn("Частичный текст модели", answer.text)

    async def test_lost_tool_and_total_deadline_show_rule_mode(self):
        call = function("read", "get_step", step_id="s2")
        with patch.object(openrouter, "_request", return_value=completion(
            finish_reason="tool_calls", tool_calls=[call],
        )):
            self.call_tool.side_effect = RuntimeError("Internal transport trace")
            answer = await self.answer()
            self.assertEqual("rules", answer.mode)
            self.assertIn("MCP", answer.text)
            self.assertNotIn("Internal transport trace", answer.text)
            with patch.object(openrouter, "TURN_TIMEOUT_SECONDS", 0.02):
                async def slow_tool(*_):
                    await asyncio.Event().wait()

                self.call_tool.side_effect = slow_tool
                answer = await self.answer()
        self.assertEqual("rules", answer.mode)
        self.assertIn("Истекло время", answer.text)

    async def test_disconnect_cancels_the_pending_model_call(self):
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def pending_request(*_):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        with patch.object(openrouter, "_request", side_effect=pending_request):
            answer = asyncio.create_task(self.answer())
            await asyncio.wait_for(started.wait(), timeout=1)
            answer.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await answer
        self.assertTrue(stopped.is_set())
        self.call_tool.assert_not_awaited()

    async def test_upstream_http_error_does_not_expose_response_body_or_credentials(self):
        requests = []
        statuses = iter([429, 307])

        def respond(request):
            requests.append(request)
            return httpx.Response(next(statuses), headers={"Location": "https://other.invalid"}, text="secret upstream")

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond), follow_redirects=True) as client:
            with self.assertRaisesRegex(openrouter.OpenRouterUnavailable, "^Достигнут лимит OpenRouter\\.$"):
                await openrouter._request("test-key", {"model": openrouter.MODEL}, client)
            with self.assertRaisesRegex(openrouter.OpenRouterUnavailable, "^OpenRouter вернул HTTP 307\\.$"):
                await openrouter._request("test-key", {"model": openrouter.MODEL}, client)
        self.assertEqual(2, len(requests))
        for request in requests:
            self.assertEqual(openrouter.ENDPOINT, str(request.url))
            self.assertEqual("POST", request.method)
            self.assertEqual("Bearer test-key", request.headers["Authorization"])
