import os
from collections.abc import AsyncIterator, Callable
from importlib import import_module

from app.schemas import ChatRequest, ChatStepUpdate


ChatProvider = Callable[[ChatRequest], AsyncIterator[str | ChatStepUpdate]]


def load_chat_provider() -> ChatProvider:
    path = os.getenv("CHAT_PROVIDER", "app.infrastructure.chat.rules:chat")
    module, separator, name = path.partition(":")
    if not separator or not module or not name:
        raise ValueError("CHAT_PROVIDER must use module:callable.")
    provider = getattr(import_module(module), name)
    if not callable(provider):
        raise TypeError("CHAT_PROVIDER must point to a callable.")
    return provider
