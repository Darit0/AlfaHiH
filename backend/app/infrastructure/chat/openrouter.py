"""Compatibility imports for the OpenRouter transport."""

from ml.chat.openrouter import (
    MODEL,
    ChatAnswer,
    ToolDefinition,
    answer_openrouter,
    external_access_issue,
    rules_fallback,
)

__all__ = [
    "MODEL", "ChatAnswer", "ToolDefinition", "answer_openrouter", "external_access_issue", "rules_fallback",
]
