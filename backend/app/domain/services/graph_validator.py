import networkx as nx

from app.domain.services.graph import build_graph
from app.domain.services.validation import DomainError, PROCESS_VALIDATOR, validate_schema


def validate_process(source: dict) -> dict:
    validate_schema(source, PROCESS_VALIDATOR, "PROCESS_SCHEMA")
    graph = build_graph(source)
    identifiers = [step["step_id"] for step in source["steps"]]
    known = set(identifiers)
    if len(known) != len(identifiers):
        raise DomainError("DUPLICATE_STEP", "Идентификаторы шагов должны быть уникальными.")
    topology = nx.DiGraph()
    topology.add_nodes_from(identifiers)
    for edge in graph["edges"]:
        if edge["target"] not in known:
            raise DomainError("UNKNOWN_EDGE_TARGET", "Связь указывает на неизвестный шаг.", [edge])
        topology.add_edge(edge["source"], edge["target"])
    if not nx.is_directed_acyclic_graph(topology):
        raise DomainError("PROCESS_CYCLE", "В линейном процессе обнаружен цикл.")
    for index, step in enumerate(source["steps"]):
        expected = identifiers[index + 1:index + 2]
        if step["next_steps"] != expected:
            raise DomainError("PROCESS_NOT_LINEAR", "Связи должны соответствовать порядку исходных шагов.", [
                {"step_id": step["step_id"], "expected": expected, "actual": step["next_steps"]}
            ])
    return graph
