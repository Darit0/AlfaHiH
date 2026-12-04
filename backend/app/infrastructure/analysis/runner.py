import logging
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from uuid import UUID

from app.application.analyses import prepare_request, prepare_result
from app.infrastructure.persistence.repository import open_repository
from app.schemas import AnalysisRequest, AnalysisResult


logger = logging.getLogger(__name__)
Provider = Callable[[AnalysisRequest], AnalysisResult | dict]


def load_provider() -> Provider:
    path = os.getenv("ANALYSIS_PROVIDER", "app.ml:analyze")
    module, separator, name = path.partition(":")
    if not separator or not module or not name:
        raise ValueError("ANALYSIS_PROVIDER must use module:callable.")
    provider = getattr(import_module(module), name)
    if not callable(provider):
        raise TypeError("ANALYSIS_PROVIDER must point to a callable.")
    return provider


class AnalysisRunner:
    def __init__(self, executor: ThreadPoolExecutor, provider: Provider, timeout: float):
        self.executor = executor
        self.provider = provider
        self.timeout = timeout

    @staticmethod
    def fail_interrupted() -> None:
        with open_repository() as storage:
            storage.fail_interrupted()

    def run(self, id: UUID, goals: list[str]) -> None:
        with open_repository() as storage:
            process = storage.claim_analysis(id)
        if process is None:
            return

        future = None
        try:
            request = prepare_request(process, goals)
            future = self.executor.submit(self.provider, request)
            payload = prepare_result(process.source_data, future.result(timeout=self.timeout))
            status, message = "COMPLETED", None
        except TimeoutError:
            if future is not None:
                future.cancel()
            logger.warning("Analysis %s exceeded its time limit", id)
            payload, status, message = None, "FAILED", "Превышено время ожидания анализа."
        except Exception:
            logger.exception("Analysis %s failed", id)
            payload, status, message = None, "FAILED", "Анализ завершился ошибкой."

        with open_repository() as storage:
            storage.finish_analysis(id, status, payload, message)
