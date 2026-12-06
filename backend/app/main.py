import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from app.application.chat_proposals import ChatProposalStore
from app.controllers.api import router
from app.controllers.chat import router as chat_router
from app.controllers.errors import ErrorResponse, register_error_handlers
from app.controllers.openapi import build_openapi
from app.infrastructure.analysis.runner import AnalysisRunner, load_provider
from app.infrastructure.chat.provider import load_chat_provider


@asynccontextmanager
async def lifespan(app: FastAPI):
    provider = load_provider()
    app.state.chat_provider = load_chat_provider()
    app.state.chat_proposals = ChatProposalStore()
    timeout = float(os.getenv("ANALYSIS_TIMEOUT_SECONDS", "60"))
    if not 0 < timeout <= 3600:
        raise ValueError("ANALYSIS_TIMEOUT_SECONDS must be between 0 and 3600.")
    await run_in_threadpool(AnalysisRunner.fail_interrupted)
    executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="process-analysis")
    app.state.analysis_runner = AnalysisRunner(executor, provider, timeout)
    try:
        yield
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="AI Process Architect", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",") if origin.strip()],
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "X-Scenario-Revision"],
)
error_responses = {
    400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 409: {"model": ErrorResponse},
    422: {"model": ErrorResponse}, 500: {"model": ErrorResponse},
}
app.include_router(router, responses=error_responses)
app.include_router(chat_router, responses=error_responses)
register_error_handlers(app)
app.openapi = partial(build_openapi, app)
