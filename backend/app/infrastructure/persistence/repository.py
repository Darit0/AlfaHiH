from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.domain.entities.records import AnalysisRecord, ProcessSnapshot, ScenarioSnapshot
from app.domain.services.validation import DomainError
from app.infrastructure.persistence.models import Analysis, Process, Scenario, SessionLocal


class Repository:
    def __init__(self, session: Session):
        self.session = session

    def _required(self, model, id: UUID, *, lock: bool = False):
        item = self.session.get(model, id, with_for_update=lock or None, populate_existing=lock)
        if item is None:
            raise DomainError("NOT_FOUND", "Запрошенный объект не найден.", status=404)
        return item

    @staticmethod
    def _process(row: Process) -> ProcessSnapshot:
        return ProcessSnapshot(row.id, row.name, row.source_data, row.graph, row.kpi)

    @staticmethod
    def _analysis(row: Analysis) -> AnalysisRecord:
        return AnalysisRecord(row.id, row.process_id, row.status, row.result, row.error_message)

    @staticmethod
    def _scenario(row: Scenario) -> ScenarioSnapshot:
        return ScenarioSnapshot(row.id, row.process_id, row.analysis_id, row.name, row.type,
                                row.parameters, row.applied_recommendations, row.kpi, row.updated_at, row.assumptions)

    def get_process(self, id: UUID) -> ProcessSnapshot:
        return self._process(self._required(Process, id))

    def add_process(self, source: dict, graph: dict, kpi: dict) -> ProcessSnapshot:
        row = Process(name=source["name"], source_data=source, graph=graph, kpi=kpi)
        self.session.add(row)
        self.session.commit()
        return self._process(row)

    def get_analysis(self, id: UUID) -> AnalysisRecord:
        return self._analysis(self._required(Analysis, id))

    def latest_completed_analysis(self, process_id: UUID) -> AnalysisRecord | None:
        row = self.session.scalar(
            select(Analysis)
            .where(Analysis.process_id == process_id, Analysis.status == "COMPLETED")
            .order_by(Analysis.completed_at.desc().nulls_last(), Analysis.created_at.desc(), Analysis.id.desc())
            .limit(1)
        )
        return self._analysis(row) if row is not None else None

    def add_analysis(self, process_id: UUID) -> AnalysisRecord:
        row = Analysis(process_id=process_id, status="PENDING")
        self.session.add(row)
        self.session.commit()
        return self._analysis(row)

    def claim_analysis(self, id: UUID) -> ProcessSnapshot | None:
        row = self.session.scalar(select(Analysis).where(Analysis.id == id).with_for_update())
        if row is None or row.status != "PENDING":
            return None
        process = self.get_process(row.process_id)
        row.status = "PROCESSING"
        self.session.commit()
        return process

    def finish_analysis(self, id: UUID, status: str, result: dict | None, message: str | None) -> None:
        self.session.execute(
            update(Analysis)
            .where(Analysis.id == id, Analysis.status == "PROCESSING")
            .values(status=status, result=result, error_message=message, completed_at=datetime.now(timezone.utc))
        )
        self.session.commit()

    def fail_interrupted(self) -> None:
        self.session.execute(
            update(Analysis)
            .where(Analysis.status.in_(("PENDING", "PROCESSING")))
            .values(status="FAILED", error_message="Анализ прерван перезапуском сервера.",
                    completed_at=datetime.now(timezone.utc))
        )
        self.session.commit()

    def list_scenarios(self, process_id: UUID) -> list[dict]:
        query = (
            select(Scenario.id, Scenario.name, Scenario.updated_at)
            .where(Scenario.process_id == process_id)
            .order_by(Scenario.updated_at.desc(), Scenario.id.desc())
        )
        return [dict(row) for row in self.session.execute(query).mappings()]

    def get_scenario(self, id: UUID, *, lock: bool = False) -> ScenarioSnapshot:
        return self._scenario(self._required(Scenario, id, lock=lock))

    def add_scenario(self, process_id: UUID, analysis_id: UUID | None, view: dict) -> ScenarioSnapshot:
        row = Scenario(process_id=process_id, analysis_id=analysis_id, name=view["parameters"]["name"],
                       type="PARAMETRIC")
        return self._save_scenario(row, view)

    def update_scenario(self, id: UUID, view: dict) -> ScenarioSnapshot:
        return self._save_scenario(self._required(Scenario, id), view)

    def _save_scenario(self, row: Scenario, view: dict) -> ScenarioSnapshot:
        for field in ("graph", "parameters", "assumptions", "applied_recommendations", "kpi"):
            setattr(row, field, view[field])
        if row.updated_at is not None and self.session.is_modified(row):
            row.updated_at = max(datetime.now(timezone.utc), row.updated_at + timedelta(microseconds=1))
        self.session.add(row)
        self.session.commit()
        return self._scenario(row)


def get_repository() -> Iterator[Repository]:
    with SessionLocal() as session:
        yield Repository(session)


open_repository = contextmanager(get_repository)
