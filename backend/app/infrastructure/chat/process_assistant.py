"""Chat provider joining OpenRouter to the host-scoped MCP tools."""

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from math import isfinite

from app.infrastructure.chat.openrouter import (
    ToolDefinition, answer_openrouter, external_access_issue, rules_fallback,
)
from app.schemas import ChatRequest, ChatStepUpdate

logger = logging.getLogger(__name__)
PREVIEW_TOOL = "preview_step_update"
MCP_TIMEOUT_SECONDS = 28
JUSTIFICATION = re.compile(
    r"\b(?:(?:гипотеза|обоснование|допущение|причина|assumption|reason)\s*[:—–-]\s*"
    r"|(?:потому что|так как|because)\s+)(?P<text>\S[\s\S]*)",
    re.IGNORECASE,
)
MINUTES = re.compile(r"(?<![\d.,+-])(\d+(?:[.,]\d+)?)\s*(?:мин(?:ут[ауы]?)?|minutes?|mins?)\b", re.IGNORECASE)
EDIT_VERB = re.compile(
    r"\b(?:(?:поставь|установи|измени|поменяй|замени|выставь|задай|сократи|уменьши|увеличь|зафиксируй|сделай)(?:те)?"
    r"|(?:хочу|можешь|можете|можно)\s+(?:поставить|установить|изменить|поменять|задать)"
    r"|set|change|update)\b",
    re.IGNORECASE,
)
CLARIFICATION = "Укажите одно значение активного времени в минутах и своё обоснование. Например: «Гипотеза: замер пилота»."
WAITING = re.compile(r"\b(?:ожидани\w*|очеред\w*|waiting|queue)\b", re.IGNORECASE)


def minutes_from(text: str) -> float | None:
    values = MINUTES.findall(text)
    if len(values) != 1:
        return None
    value = float(values[0].replace(",", "."))
    return value if isfinite(value) else None


async def chat(context: ChatRequest) -> AsyncIterator[str | ChatStepUpdate]:
    issue = external_access_issue(context)
    if issue is not None:
        yield rules_fallback(context, issue).text
        return

    reason = JUSTIFICATION.search(context.message)
    command = context.message[:reason.start()] if reason else context.message
    minutes = minutes_from(command)
    following_up = reason is not None and not command.strip()
    if following_up:
        # A reply containing just the justification may complete the preceding user command.
        command = next((turn.content for turn in reversed(context.history) if turn.role == "user"), "")
        minutes = minutes_from(command) if EDIT_VERB.search(command) and not JUSTIFICATION.search(command) else None

    proposal_supported = context.supports_proposals and context.scenario is not None
    edit_requested = EDIT_VERB.search(command) is not None
    if proposal_supported and edit_requested and WAITING.search(command):
        yield "Чат поддерживает правку активного времени. Ожидание можно изменить в ручном редакторе To-Be."
        return
    preview_allowed = proposal_supported and edit_requested and reason is not None and minutes is not None
    if proposal_supported and edit_requested and not preview_allowed:
        yield CLARIFICATION
        return

    model_context = context
    if preview_allowed and following_up:
        model_context = context.model_copy(update={"message": f"{command}\nГипотеза: {reason['text']}"})

    candidate = None
    preview_issue = None
    try:
        # Keep the optional integration separate from the rules-only startup path.
        from app.infrastructure.chat.mcp_tools import open_process_tools

        async with asyncio.timeout(MCP_TIMEOUT_SECONDS):
            async with open_process_tools(context) as session:
                listed = await session.list_tools()
                tools = [
                    ToolDefinition(tool.name, tool.description or "", tool.inputSchema)
                    for tool in listed.tools
                    if tool.name != PREVIEW_TOOL or preview_allowed
                ]

                async def call_tool(name: str, arguments: dict) -> dict:
                    nonlocal candidate, preview_issue
                    if name == PREVIEW_TOOL:
                        if not preview_allowed or arguments.get("processing_min") != minutes:
                            preview_issue = CLARIFICATION
                            return {"error": {"code": "PREVIEW_INTENT_MISMATCH", "message": preview_issue}}
                        arguments = arguments | {"processing_assumption": reason["text"].strip()}
                    result = await session.call_tool(name, arguments)
                    logger.info("MCP tool %s completed (is_error=%s)", name, result.isError)
                    data = result.structuredContent
                    if not isinstance(data, dict):
                        raise ValueError("MCP returned no structured content.")
                    if name == PREVIEW_TOOL:
                        if result.isError:
                            preview_issue = data.get("error", {}).get("message") or "Предпросмотр недоступен."
                        elif context.scenario and data["scenario_id"] == str(context.scenario.id):
                            candidate = ChatStepUpdate(
                                step_id=data["step_id"],
                                processing_min=data["after"],
                                processing_assumption=data["assumption"],
                            )
                            return {key: value for key, value in data.items() if key != "scenario_id"}
                        else:
                            raise ValueError("MCP returned a preview outside the selected scenario.")
                    return data

                answer = await answer_openrouter(model_context, tools=tools, call_tool=call_tool)
    except Exception as error:
        logger.warning("Process assistant MCP session failed (%s)", type(error).__name__)
        yield rules_fallback(context, "Инструменты MCP недоступны для этого запроса.").text
        return

    if answer.mode == "openrouter" and preview_issue:
        yield f"{preview_issue} Для правки используйте ручной редактор To-Be."
        return
    if answer.mode == "openrouter" and candidate is not None:
        yield "Предпросмотр готов. Проверьте карточку и подтвердите правку, чтобы сохранить её."
        yield candidate
    else:
        yield answer.text
