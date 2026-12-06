"""Optional qualitative advice on top of the shared, deterministic chat turns."""

import asyncio
import logging
from collections.abc import AsyncIterator

from app.schemas import ChatRequest, ChatStepUpdate
from ml.chat.openrouter import ToolDefinition, answer_openrouter, external_access_issue, rules_fallback
from ml.chat.rules import local_fragments, local_turn

logger = logging.getLogger(__name__)
READ_TOOLS = {"get_step", "get_kpi", "get_recommendations"}
MCP_TIMEOUT_SECONDS = 28


async def chat(context: ChatRequest) -> AsyncIterator[str | ChatStepUpdate]:
    reply = local_turn(context)
    if reply is not None:
        async for fragment in local_fragments(reply):
            yield fragment
        return
    issue = external_access_issue(context)
    if issue is not None:
        yield rules_fallback(context, issue).text
        return
    try:
        from app.infrastructure.chat.mcp_tools import open_process_tools

        async with asyncio.timeout(MCP_TIMEOUT_SECONDS):
            async with open_process_tools(context) as session:
                listed = await session.list_tools()
                tools = [ToolDefinition(tool.name, tool.description or "", tool.inputSchema)
                         for tool in listed.tools if tool.name in READ_TOOLS]

                async def call_tool(name: str, arguments: dict) -> dict:
                    if name not in READ_TOOLS:
                        return {"error": {"code": "UNKNOWN_TOOL", "message": "Инструмент недоступен."}}
                    result = await session.call_tool(name, arguments)
                    logger.info("MCP tool %s completed (is_error=%s)", name, result.isError)
                    if not isinstance(result.structuredContent, dict):
                        raise ValueError("MCP returned no structured content.")
                    return result.structuredContent

                answer = await answer_openrouter(context, tools=tools, call_tool=call_tool)
    except Exception as error:
        logger.warning("Process assistant MCP session failed (%s)", type(error).__name__)
        yield rules_fallback(context, "Инструменты MCP недоступны для этого запроса.").text
        return
    yield answer.text
