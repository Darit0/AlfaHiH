from copy import deepcopy


def build_graph(source: dict) -> dict:
    return {
        "nodes": deepcopy(source["steps"]),
        "edges": [
            {"source": step["step_id"], "target": target}
            for step in source["steps"]
            for target in step["next_steps"]
        ],
    }
