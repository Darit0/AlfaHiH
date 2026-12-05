from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock
from time import monotonic
from uuid import UUID, uuid4

from app.application.chat_tools import build_step_preview
from app.application.scenarios import scenario_view
from app.application.storage import Storage
from app.domain.services.validation import DomainError
from app.schemas import ChatRequest, ChatStepUpdate


PROPOSAL_TTL_SECONDS = 600
PROPOSAL_CAPACITY = 512


@dataclass
class PendingProposal:
    process_id: UUID
    scenario_id: UUID
    revision: datetime
    change: ChatStepUpdate
    preview: dict
    expires_at: float
    used: bool = False
    lock: Lock = field(default_factory=Lock, repr=False)


class ChatProposalStore:
    """One bounded, short-lived registry shared by requests in a single worker."""

    def __init__(self) -> None:
        self._records: OrderedDict[UUID, PendingProposal] = OrderedDict()
        self._lock = Lock()

    def issue(self, context: ChatRequest, change: ChatStepUpdate) -> dict:
        saved = context.scenario._saved if context.scenario else None
        if saved is None:
            raise DomainError("CHAT_SCENARIO_REQUIRED", "Для правки выберите сохранённый сценарий.", status=409)
        preview, _ = build_step_preview(context.source_data, saved, change)
        id = uuid4()
        with self._lock:
            now = monotonic()
            while self._records and next(iter(self._records.values())).expires_at <= now:
                self._records.popitem(last=False)
            if len(self._records) >= PROPOSAL_CAPACITY:
                self._records.popitem(last=False)
            self._records[id] = PendingProposal(
                context.process_id, saved.id, saved.updated_at, change, deepcopy(preview), now + PROPOSAL_TTL_SECONDS,
            )
        return {"proposal_id": id, "scenario_id": saved.id, **preview}

    def _find(self, scenario_id: UUID, id: UUID) -> PendingProposal:
        with self._lock:
            record = self._records.get(id)
        if record is None or record.scenario_id != scenario_id:
            raise DomainError("CHAT_PROPOSAL_NOT_FOUND", "Предложение не найдено для этого сценария.", status=404)
        return record

    def confirm(self, storage: Storage, scenario_id: UUID, id: UUID) -> dict:
        record = self._find(scenario_id, id)
        with record.lock:
            self._check_expiry(record)
            if record.used:
                raise DomainError("CHAT_PROPOSAL_USED", "Предложение уже применено.", status=409)
            scenario = storage.get_scenario(scenario_id, lock=True)
            self._check_expiry(record)
            if scenario.process_id != record.process_id:
                raise DomainError("CHAT_PROPOSAL_NOT_FOUND", "Предложение не найдено для этого сценария.", status=404)
            if scenario.updated_at != record.revision:
                raise DomainError("CHAT_PROPOSAL_STALE", "Сценарий изменился. Запросите новый предпросмотр.", status=409)
            source = storage.get_process(record.process_id).source_data
            preview, view = build_step_preview(source, scenario, record.change)
            if preview != record.preview:
                raise DomainError("CHAT_PROPOSAL_STALE", "Предпросмотр изменился. Запросите новый.", status=409)
            saved = storage.update_scenario(scenario_id, view)
            record.used = True
            return scenario_view(saved, view)

    @staticmethod
    def _check_expiry(record: PendingProposal) -> None:
        if record.expires_at <= monotonic():
            raise DomainError("CHAT_PROPOSAL_NOT_FOUND", "Срок предложения истёк. Запросите новый предпросмотр.", status=404)
