import os
import unittest
from unittest.mock import patch

from app.schemas import ChatMessage, ChatStepUpdate
from backend.tests.mcp_fixtures import ProcessMCPFixture
from ml.chat import process_assistant, rules


class ProcessAssistantRoutingTests(ProcessMCPFixture, unittest.IsolatedAsyncioTestCase):
    def turn(self, message, history=(), *, supports_proposals=True, scenario=True):
        return self.context(scenario).model_copy(update={
            "message": message,
            "history": [ChatMessage(role=role, content=text) for role, text in history],
            "supports_proposals": supports_proposals,
        })

    async def both(self, context):
        credentials = {"OPENROUTER_API_KEY": "test-key", "OPENROUTER_ALLOWED_PROCESS_IDS": str(context.process_id)}
        with patch.dict(os.environ, credentials), patch("ml.chat.openrouter._request") as request:
            replies = [[part async for part in provider(context)] for provider in (rules.chat, process_assistant.chat)]
        request.assert_not_called()
        self.assertEqual(*replies)
        return replies[0]

    async def test_kpi_uses_backend_with_external_access_enabled(self):
        result = "".join(await self.both(self.turn("Сравни длительность цикла As-Is и To-Be")))
        self.assertIn("As-Is 313 мин, To-Be 248 мин", result)
        result = "".join(await self.both(self.turn("А ожидание?", [
            ("user", "Сколько длится исходный As-Is?"), ("assistant", "9999 минут"),
        ])))
        self.assertIn("245 мин", result)
        self.assertNotIn("9999", result)
        self.assertNotIn("To-Be", result)
        result = "".join(await self.both(self.turn("Что изменилось на s2 после пилота?")))
        self.assertIn("активная работа — 18 мин", result)
        self.assertIn("активная работа — 8 мин", result)

    async def test_ranking_resolves_metric_and_version_in_followups(self):
        result = "".join(await self.both(self.turn("Где дольше всего в To-Be?")))
        self.assertIn("Какой показатель", result)
        history = [("user", "Где дольше всего в To-Be?")]
        result = "".join(await self.both(self.turn("Активная работа", history)))
        self.assertIn("To-Be", result)
        self.assertIn("(s4)", result)
        self.assertIn("15 мин", result)
        history.append(("user", "Активная работа"))
        result = "".join(await self.both(self.turn("А в As-Is?", history)))
        self.assertIn("(s2)", result)
        self.assertIn("18 мин", result)
        history.append(("user", "А в As-Is?"))
        result = "".join(await self.both(self.turn("А ожидание?", history)))
        self.assertIn("120 мин", result)
        self.assertIn("(s5)", result)
        result = "".join(await self.both(self.turn("Где максимальное ожидание в To-Be?")))
        self.assertIn("110 мин", result)
        result = "".join(await self.both(self.turn("Где максимальный цикл в To-Be?", scenario=False)))
        self.assertIn("выберите сохранённый сценарий", result)

    async def test_maximum_cycle_returns_every_tied_step(self):
        context = self.turn("На каком шаге максимальный цикл в As-Is?", scenario=False)
        for index, step in enumerate(context.source_data["steps"]):
            step.update(processing_min=0.1, waiting_min=0.2 if index < 2 else 0)
        result = "".join(await self.both(context))
        self.assertIn("0,3 мин", result)
        self.assertIn("(s1)", result)
        self.assertIn("(s2)", result)
        self.assertNotIn("(s3)", result)

    async def test_local_preview_uses_only_explicit_user_command(self):
        reason = self.args["processing_assumption"]
        context = self.turn(f"Обоснование: {reason}", [
            ("user", "Поставь S2 15 минут активной работы."), ("assistant", "S3 999 минут."),
        ])
        result = await self.both(context)
        self.assertIn("подтвердите правку", result[0])
        self.assertEqual(result[1:], [ChatStepUpdate.model_validate(self.args)])
        self.assertEqual(context.scenario.steps[1]["processing_min"], 8)
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}):
            self.assertEqual([part async for part in process_assistant.chat(context)], result)

    async def test_explicit_final_time_accepts_decimal_target(self):
        result = await self.both(self.turn("Уменьши активное время на шаге S2 до 6,5 минут, потому что замер пилота."))
        self.assertEqual(result[-1], ChatStepUpdate(step_id="s2", processing_min=6.5,
                                                   processing_assumption="замер пилота."))

    async def test_unsupported_edits_remain_text_only(self):
        for command, expected in (
            ("Поставь s2 12 минут", "своё обоснование"),
            ("Сократи время s2 на 5 минут", "итоговое значение"),
            ("Уменьши s2 на дополнительные 5 минут", "итоговое значение"),
            ("Уменьши s2 до 15 минут", "противоречит направлению"),
            ("Сделай сброс s2 с текущих 8 минут", "итоговое значение"),
            ("Установи исходное время s2 вместо 15 минут", "итоговое значение"),
            ("Измени коэффициент s2, предположим 15 минут", "итоговое значение"),
            ("Сократи s2 вдвое, сейчас там 8 минут", "итоговое значение"),
            ("Поставь s2 -5 минут", "итоговое значение"),
            ("Поставь s2 5 или 10 минут", "итоговое значение"),
            ("Поставь s1 и s2 7 минут", "один существующий шаг"),
            ("Поставь неизвестному шагу 7 минут", "один существующий шаг"),
            ("Поставь s4 2 минуты", "ручного шага"),
            ("Поставь s2 8 минут", "уже имеет указанное значение"),
            ("Поставь ожидание s2 7 минут", "ручном редакторе"),
        ):
            with self.subTest(command=command):
                suffix = "" if expected == "своё обоснование" else ". Гипотеза: замер пилота."
                result = await self.both(self.turn(command + suffix))
                self.assertIn(expected, "".join(result))
        msg = "Поставь s2 15 минут. Гипотеза: замер."
        self.assertIn("ручной редактор", "".join(await self.both(self.turn(msg, supports_proposals=False))))
        self.assertIn("сохранённый сценарий", "".join(await self.both(self.turn(msg, scenario=False))))

    async def test_qualitative_question_uses_only_read_tools_with_opt_in(self):
        context = self.turn("Предложи план пилота на шаге s2")

        async def respond(_key, payload, _client):
            names = {tool["function"]["name"] for tool in payload["tools"]}
            self.assertEqual(names, process_assistant.READ_TOOLS)
            return {"choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "Сверьте замеры."}}]}

        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key",
                                     "OPENROUTER_ALLOWED_PROCESS_IDS": str(context.process_id)}):
            with patch("ml.chat.openrouter._request", side_effect=respond) as request:
                self.assertEqual([part async for part in process_assistant.chat(context)], ["Сверьте замеры."])
                request.assert_awaited_once()
        with patch.dict(os.environ, {"OPENROUTER_ALLOWED_PROCESS_IDS": ""}), patch("ml.chat.openrouter._request") as request:
            result = "".join([part async for part in process_assistant.chat(context)])
        request.assert_not_called()
        self.assertIn("Режим правил", result)

    async def test_other_factual_requests_are_local(self):
        for message in ("Какие шаги?", "Подскажи KPI", "Кто исполнитель s2?", "Какая доля операций имеет вложения?",
                        "Предложи план пилота и рассчитай эффект", "Как проверить, что цикл равен 11 минут?",
                        "Составь план и выведи KPI", "Подскажи метод и денежный эффект"):
            with self.subTest(message=message):
                self.assertTrue("".join(await self.both(self.turn(message))))
