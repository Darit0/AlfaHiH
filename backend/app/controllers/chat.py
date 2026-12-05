import asyncio
import json
import logging
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Annotated
from uuid import UUID

from anyio import create_task_group, move_on_after
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import Field, StrictBool
from starlette.concurrency import run_in_threadpool
from starlette.types import Receive, Scope, Send

from app.application.chat import prepare_chat
from app.application.chat_proposals import ChatProposalStore
from app.application.storage import Storage
from app.controllers.dto import Comparison, InputModel, ScenarioView
from app.domain.services.validation import DomainError
from app.infrastructure.chat.provider import ChatProvider
from app.infrastructure.persistence.repository import get_repository
from app.schemas import ChatMessage, ChatRequest, ChatStepUpdate, ChatText


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")
ChatStorage = Annotated[Storage, Depends(get_repository, scope="function")]
CHAT_TIMEOUT_SECONDS = 30


class ChatStreamInput(InputModel):
    scenario_id: UUID | None = None
    analysis_id: UUID | None = None
    message: ChatText
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)
    supports_proposals: StrictBool = False


class ChatProposalCard(InputModel):
    proposal_id: UUID
    scenario_id: UUID
    step_id: str
    before: float
    after: float
    comparison: Comparison
    assumption: str


def event(kind: str, data: dict) -> str:
    return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def events(context: ChatRequest, provider: ChatProvider, proposals: ChatProposalStore) -> AsyncGenerator[str, None]:
    iterator: AsyncIterator[str | ChatStepUpdate] | None = None
    authority = context.model_copy(deep=True) if context.supports_proposals else None
    candidate = None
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
            if isinstance(fragment, ChatStepUpdate):
                if authority is not None:
                    if candidate is not None:
                        raise DomainError("CHAT_PROPOSAL_LIMIT", "За один ответ доступна одна правка.")
                    candidate = ChatStepUpdate.model_validate(fragment.model_dump())
                continue
            if not isinstance(fragment, str):
                raise TypeError("Chat provider must yield text or ChatStepUpdate.")
            if fragment:
                yield event("token", {"text": fragment})
        if candidate is not None:
            card = proposals.issue(authority, candidate)
            yield event("proposal", ChatProposalCard.model_validate(card).model_dump(mode="json"))
        yield event("done", {})
    except TimeoutError:
        yield event("error", {"code": "CHAT_TIMEOUT", "message": "Превышено время ожидания ответа."})
    except DomainError as error:
        yield event("error", {"code": error.code, "message": error.message})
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
        "Отключение клиента прерывает выполнение без завершающего события. "
        "С supports_proposals=true перед done может прийти одна карточка proposal."
    ),
    responses={
        200: {
            "description": "Поток UTF-8. События token, опциональное proposal и финальное done либо error.",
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
    openapi_extra={"x-sse-events": {
        "token": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}},
        "proposal": {"$ref": "#/components/schemas/ChatProposalCard"},
        "done": {"type": "object", "additionalProperties": False},
        "error": {"type": "object", "required": ["code", "message"], "properties": {
            "code": {"type": "string"}, "message": {"type": "string"},
        }},
    }},
)
def stream_chat(id: UUID, payload: ChatStreamInput, storage: ChatStorage, request: Request):
    context = prepare_chat(
        storage, id, payload.scenario_id, payload.analysis_id, payload.message, payload.history, payload.supports_proposals,
    )
    return ChatResponse(events(context, request.app.state.chat_provider, request.app.state.chat_proposals))


@router.post(
    "/scenarios/{id}/chat-proposals/{proposal_id}/confirm",
    response_model=ScenarioView,
    summary="Подтвердить одну правку из чата",
    description=(
        "Запрос без тела. Применяется только выданное сервером предложение. "
        "404 CHAT_PROPOSAL_NOT_FOUND для чужой, неизвестной или истёкшей карточки. "
        "409 CHAT_PROPOSAL_STALE для устаревшей ревизии, 409 CHAT_PROPOSAL_USED для повтора. "
        "Непустое тело отклоняется с 422 CHAT_CONFIRM_BODY."
    ),
)
async def confirm_chat_proposal(id: UUID, proposal_id: UUID, storage: ChatStorage, request: Request):
    async for chunk in request.stream():
        if chunk:
            raise DomainError("CHAT_CONFIRM_BODY", "Подтверждение не принимает тело запроса.")
    return await run_in_threadpool(request.app.state.chat_proposals.confirm, storage, id, proposal_id)
