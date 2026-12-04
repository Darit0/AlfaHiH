from uuid import UUID

from app.application.storage import Storage
from app.domain.entities.records import ProcessSnapshot
from app.domain.services.calculator import calculate, parameters
from app.domain.services.graph_validator import validate_process


def process_view(process: ProcessSnapshot) -> dict:
    return {"id": process.id, "process_id": process.source_data["process_id"], "name": process.name,
            "source_data": process.source_data, "graph": process.graph,
            "parameters": parameters(process.source_data), "kpi": process.kpi}


def import_process(storage: Storage, source: dict) -> dict:
    graph = validate_process(source)
    kpi = calculate(source["steps"], parameters(source))
    return process_view(storage.add_process(source, graph, kpi))


def get_process(storage: Storage, id: UUID) -> dict:
    return process_view(storage.get_process(id))


def get_process_kpi(storage: Storage, id: UUID) -> dict:
    return storage.get_process(id).kpi
