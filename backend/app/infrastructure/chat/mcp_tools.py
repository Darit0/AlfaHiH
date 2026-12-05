import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from mcp import ClientSession, types
from mcp.server import Server
from mcp.shared.memory import create_connected_server_and_client_session
from pydantic import ValidationError

from app.application import chat_tools
from app.domain.services.validation import DomainError
from app.schemas import ChatRequest, ChatStepUpdate, ContractModel, Identifier


KPI_UNITS = {
    "active_minutes": "min/case",
    "waiting_minutes": "min/case",
    "cycle_minutes": "min/case",
    "monthly_labor_hours": "h/month",
    "monthly_labor_cost_rub": "RUB/month",
}


class StepArguments(ContractModel):
    step_id: Identifier


class KPIArguments(ContractModel):
    pass


class RecommendationArguments(ContractModel):
    step_id: Identifier | None = None


def _get_step(context: ChatRequest, step_id: str) -> dict:
    data = chat_tools.get_step(context, step_id)
    data["assumptions"] = [item for item in context.scenario.assumptions if item["step_id"] == step_id] \
        if context.scenario else []
    return data


def _get_kpi(context: ChatRequest) -> dict:
    return chat_tools.get_kpi(context) | {
        "original_context": {key: context.source_data[key] for key in ("monthly_volume", "hourly_cost_rub")},
        "units": KPI_UNITS,
    }


def _preview_step_update(context: ChatRequest, **arguments) -> dict:
    preview = chat_tools.preview_step_update(context, **arguments)
    return {"scenario_id": str(context.scenario.id), **preview}


def _error_result(code: str, message: str) -> types.CallToolResult:
    error = {"error": {"code": code, "message": message}}
    return types.CallToolResult(
        isError=True,
        content=[types.TextContent(type="text", text=json.dumps(error, ensure_ascii=False))],
        structuredContent=error,
    )


def _process_server(context: ChatRequest) -> Server:
    server = Server("process-architect")
    tools = {
        "get_step": (StepArguments, "Read a step by its exact ID in the active process, its policy, "
                     "and its saved To-Be decision and assumptions, if available.", _get_step),
        "get_kpi": (KPIArguments, "Read authoritative KPI, units and comparison conditions in the active context.",
                    _get_kpi),
        "get_recommendations": (RecommendationArguments, "Read saved recommendations and related findings. "
                                "Omit step_id to read the selected analysis across the active process.",
                                chat_tools.get_recommendations),
        "preview_step_update": (ChatStepUpdate, "Preview a new active time in minutes for one existing step "
                                "in the saved To-Be. The user must provide the time and its justification.",
                                _preview_step_update),
    }

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        return [types.Tool(
            name=name,
            description=description,
            inputSchema=arguments.model_json_schema(),
            annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
        ) for name, (arguments, description, _) in tools.items()]

    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict) -> dict | types.CallToolResult:
        tool = tools.get(name)
        if tool is None:
            return _error_result("UNKNOWN_TOOL", "Инструмент отсутствует в текущем чате.")
        argument_model, _, run = tool
        try:
            args = argument_model.model_validate(arguments)
            saved = context.scenario._saved if context.scenario else None
            if saved is not None and (saved.process_id != context.process_id or saved.id != context.scenario.id):
                return _error_result("SCENARIO_PROCESS_MISMATCH", "Сценарий недоступен в текущем чате.")
            return run(context, **args.model_dump(exclude_unset=True))
        except ValidationError:
            return _error_result("INVALID_TOOL_ARGUMENTS", "Проверьте параметры инструмента.")
        except DomainError as error:
            return _error_result(error.code, error.message)

    return server


@asynccontextmanager
async def open_process_tools(context: ChatRequest) -> AsyncIterator[ClientSession]:
    """Open an initialized MCP session over the SDK's in-process message streams."""
    async with create_connected_server_and_client_session(
        _process_server(context), read_timeout_seconds=timedelta(seconds=5),
    ) as session:
        yield session
