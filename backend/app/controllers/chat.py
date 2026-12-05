import asyncio
import json
import logging
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Annotated
from uuid import UUID

from anyio import create_task_group, move_on_after
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import Field
from starlette.types import Receive, Scope, Send

from app.application.chat import prepare_chat
from app.application.storage import Storage
from app.controllers.dto import InputModel
from app.infrastructure.chat.provider import ChatProvider
from app.infrastructure.persistence.repository import get_repository
from app.schemas import ChatMessage, ChatRequest, ChatText


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")
ChatStorage = Annotated[Storage, Depends(get_repository, scope="function")]
CHAT_TIMEOUT_SECONDS = 30


class ChatStreamInput(InputModel):
    scenario_id: UUID | None = None
    analysis_id: UUID | None = None
    message: ChatText
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)


def event(kind: str, data: dict) -> str:
    return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def events(context: ChatRequest, provider: ChatProvider) -> AsyncGenerator[str, None]:
    iterator: AsyncIterator[str] | None = None
    loop = asyncio.get_running_loop()
    deadline = loop.time() + CHAT_TIMEOUT_SECONDS
    try:
        iterator = aiter(provider(context))
        while True:
            if loop.time() >= deadline:
                raise TimeoutError
            try:
                async with asyncio.timeout_at(deadline):
                    fragment = await anext(iterator)
            except StopAsyncIteration:
                break
            if not isinstance(fragment, str):
                raise TypeError("Chat provider must yield strings.")
            if fragment:
                yield event("token", {"text": fragment})
        yield event("done", {})
    except TimeoutError:
        yield event("error", {"code": "CHAT_TIMEOUT", "message": "Превышено время ожидания ответа."})
    except Exception as error:
        logger.warning("Chat provider failed (%s)", type(error).__name__)
        yield event("error", {"code": "CHAT_PROVIDER_FAILED", "message": "Не удалось получить ответ чата."})
    finally:
        close = getattr(iterator, "aclose", None)
        if close is not None:
            with move_on_after(1, shield=True):
                try:
                    await close()
                except Exception as error:
                    logger.warning("Chat provider cleanup failed (%s)", type(error).__name__)


class ChatResponse(StreamingResponse):
    """Cancel the producer upon disconnect even while waiting for its next fragment."""

    def __init__(self, stream: AsyncGenerator[str, None]):
        self.stream = stream
        super().__init__(stream, media_type="text/event-stream",
                         headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async with create_task_group() as group:
            async def stop_on_disconnect() -> None:
                await self.listen_for_disconnect(receive)
                group.cancel_scope.cancel()

            group.start_soon(stop_on_disconnect)
            try:
                await self.stream_response(send)
            except OSError:
                # The connection may close before the ASGI disconnect message arrives.
                pass
            finally:
                group.cancel_scope.cancel()
                with move_on_after(2, shield=True):
                    await self.stream.aclose()


@router.post(
    "/processes/{id}/chat/stream",
    response_class=StreamingResponse,
    summary="Чат по процессу и сохранённому To-Be",
    description=(
        "Контекст загружается по UUID процесса. Используется явный завершённый анализ, "
        "затем завершённый анализ сценария, затем последний завершённый анализ процесса. "
        "История передаётся клиентом. Таймаут ответа 30 секунд. "
        "Ошибки до потока возвращаются как JSON, после начала — событием error. "
        "Отключение клиента прерывает выполнение без завершающего события."
    ),
    responses={
        200: {
            "description": "Поток UTF-8. События token с text и одно финальное done или error.",
            "content": {
                "text/event-stream": {
                    "schema": {"type": "string"},
                    "examples": {
                        "completed": {"value": 'event: token\ndata: {"text":"Цикл As-Is — 313 мин."}\n\nevent: done\ndata: {}\n\n'},
                        "provider_error": {
                            "value": 'event: error\ndata: {"code":"CHAT_PROVIDER_FAILED","message":"Не удалось получить ответ чата."}\n\n'
                        },
                    },
                },
            },
        },
    },
)
def stream_chat(id: UUID, payload: ChatStreamInput, storage: ChatStorage, request: Request):
    context = prepare_chat(storage, id, payload.scenario_id, payload.analysis_id, payload.message, payload.history)
    return ChatResponse(events(context, request.app.state.chat_provider))
