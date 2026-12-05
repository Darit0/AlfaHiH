"""Opt-in test provider for the live chat proposal smoke."""

import json
from collections.abc import AsyncIterator

from app.application.chat_tools import get_kpi, get_recommendations, get_step, preview_step_update
from app.schemas import ChatRequest, ChatStepUpdate


async def chat(context: ChatRequest) -> AsyncIterator[str | ChatStepUpdate]:
    payload = json.loads(context.message)
    mode = payload.pop("mode", "normal")
    change = ChatStepUpdate.model_validate(payload)
    if mode == "normal" and context.supports_proposals:
        args = change.model_dump()
        assert get_step(context, change.step_id)["as_is"]["step_id"] == change.step_id
        assert get_kpi(context)["comparison"] is not None
        assert "recommendations" in get_recommendations(context, change.step_id)
        preview_step_update(context, **args)
    yield "Результат тестового провайдера."
    yield change
    if mode == "fail":
        raise RuntimeError("Test failure after candidate")
