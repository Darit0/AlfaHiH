import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from app.domain.services.validation import DomainError


logger = logging.getLogger(__name__)


class ErrorInfo(BaseModel):
    code: str
    message: str
    details: list[dict]


class ErrorResponse(BaseModel):
    error: ErrorInfo


def error_response(status: int, code: str, message: str, details: list | None = None, headers=None):
    return JSONResponse(status_code=status, content={
        "error": {"code": code, "message": message, "details": details or []},
    }, headers=headers)


async def domain_error(request: Request, error: DomainError):
    return error_response(error.status, error.code, error.message, error.details)


async def invalid_request(request: Request, error: RequestValidationError):
    return validation_error(error)


def validation_error(error):
    errors = error.errors()
    invalid_json = any(item["type"] == "json_invalid" for item in errors)
    details = [{"path": item["loc"], "message": item["msg"]} for item in errors]
    if invalid_json:
        return error_response(400, "INVALID_JSON", "Не удалось прочитать JSON.", details)
    return error_response(422, "INVALID_REQUEST", "Проверьте поля запроса.", details)


async def http_error(request: Request, error: HTTPException):
    return error_response(error.status_code, "HTTP_ERROR", str(error.detail), headers=error.headers)


async def unexpected_error(request: Request, error: Exception):
    logger.error("Request failed: %s %s", request.method, request.url.path, exc_info=error)
    return error_response(500, "INTERNAL_ERROR", "Внутренняя ошибка сервера.")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, domain_error)
    app.add_exception_handler(RequestValidationError, invalid_request)
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(Exception, unexpected_error)
