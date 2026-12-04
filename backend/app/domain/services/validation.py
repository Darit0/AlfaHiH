import json
import math
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


DATASETS = Path(__file__).resolve().parents[4] / "datasets"
PROCESS_SCHEMA = json.loads((DATASETS / "process.schema.json").read_text())
TO_BE_SCHEMA = json.loads((DATASETS / "to_be.schema.json").read_text())
PROCESS_VALIDATOR = Draft202012Validator(PROCESS_SCHEMA)
TO_BE_VALIDATOR = Draft202012Validator(TO_BE_SCHEMA)


class DomainError(Exception):
    def __init__(self, code: str, message: str, details: list | None = None, status: int = 422):
        self.code = code
        self.message = message
        self.details = details or []
        self.status = status
        super().__init__(message)


def ensure_finite(value: Any, path: tuple = ()) -> None:
    stack = [(value, path)]
    while stack:
        item, item_path = stack.pop()
        if isinstance(item, float) and not math.isfinite(item):
            raise DomainError("NON_FINITE_NUMBER", "Число должно быть конечным.", [{"path": item_path}])
        if isinstance(item, str) and ("\x00" in item or any(0xD800 <= ord(char) <= 0xDFFF for char in item)):
            raise DomainError("INVALID_TEXT", "Строка содержит недопустимый символ.", [{"path": item_path}])
        if isinstance(item, dict):
            for key, child in item.items():
                stack.append((key, item_path))
                stack.append((child, (*item_path, key)))
        elif isinstance(item, list):
            stack.extend((v, (*item_path, i)) for i, v in enumerate(item))


def validate_schema(payload: Any, validator: Draft202012Validator, code: str) -> None:
    ensure_finite(payload)
    errors = sorted(validator.iter_errors(payload), key=lambda error: tuple(map(str, error.path)))
    if errors:
        details = []
        for error in errors:
            message = error.message
            if error.validator == "not":
                fields = error.validator_value.get("required", [])
                message = f"Укажите только одно из полей: {', '.join(fields)}."
            details.append({"path": list(error.path), "message": message})
        raise DomainError(code, details[0]["message"], details)
