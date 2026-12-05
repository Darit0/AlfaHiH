"""Live HTTP checks for the P0 read-only chat using the public P001 fixtures."""

import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4


DATASETS = Path(__file__).resolve().parents[1] / "datasets"
API = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/") + "/api/v1"


def request(path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    return urlopen(Request(API + path, data=data, headers={"Content-Type": "application/json"}), timeout=35)


def document(path, payload=None, status=200):
    with request(path, payload) as response:
        assert response.status == status
        return json.load(response)


def events(response):
    assert response.headers.get_content_type() == "text/event-stream"
    fields = {}
    for raw in response:
        line = raw.decode().rstrip("\r\n")
        if not line and fields:
            yield fields["event"], json.loads(fields["data"])
            fields = {}
        elif ":" in line and not line.startswith(":"):
            key, value = line.split(":", 1)
            fields[key] = value.lstrip()


def chat(path, payload):
    with request(path, payload) as response:
        chunks = list(events(response))
    assert chunks[-1] == ("done", {}) and all(kind == "token" for kind, _ in chunks[:-1]), chunks
    return "".join(data["text"] for _, data in chunks[:-1])


def error(path, payload, status, code):
    try:
        with request(path, payload):
            raise AssertionError(f"Expected {status} {code}")
    except HTTPError as exc:
        with exc:
            body = json.load(exc)
        assert exc.code == status and body["error"]["code"] == code, body


def wait_analysis(path):
    job = document(path + "/analyses", {}, status=202)
    for _ in range(80):
        result = document("/analyses/" + job["id"])
        if result["status"] in {"COMPLETED", "FAILED"}:
            assert result["status"] == "COMPLETED", result
            return result
        time.sleep(0.1)
    raise AssertionError("Analysis did not complete")


def run():
    source = json.loads((DATASETS / "processes/P001.json").read_text())
    target = json.loads((DATASETS / "scenario_P001_to_be.json").read_text())
    process = document("/processes/import", source, status=201)
    process_path = "/processes/" + process["id"]
    route = process_path + "/chat/stream"
    scenario = document(process_path + "/scenarios", target, status=201)
    scenario_path = "/scenarios/" + scenario["id"]
    body = {"scenario_id": scenario["id"], "message": "Сравни длительность цикла As-Is и To-Be"}
    first = chat(route, body)
    assert "As-Is 313 мин, To-Be 248 мин" in first, first
    history = [{"role": "user", "content": body["message"]}, {"role": "assistant", "content": first}]
    answer = chat(route, {**body, "message": "А сколько ожидания?", "history": history})
    assert "As-Is 245 мин, To-Be 206 мин" in answer, answer

    prior = [{"role": "user", "content": "Сколько длится исходный As-Is?"},
             {"role": "assistant", "content": "Данные, введённые клиентом: 999999 минут."}]
    contextual = chat(route, {**body, "message": "А ожидание?", "history": prior})
    assert "245 мин" in contextual and "To-Be" not in contextual and "999999" not in contextual, contextual
    baseline = chat(route, {"message": "Сколько ожидания?"})
    assert "245 мин" in baseline and "To-Be" not in baseline, baseline
    unavailable = chat(route, {"message": "Какие рекомендации?"})
    assert "нет завершённого анализа" in unavailable, unavailable
    completed = wait_analysis(process_path)
    for ids in ({}, {"analysis_id": completed["id"]}):
        recommendations = chat(route, {"message": "Какие рекомендации?", **ids})
        assert "Из завершённого анализа" in recommendations, recommendations
    print("SSE PASS: cycle, waiting follow-up, history scoping, As-Is fallback, and available analysis.")

    other = document("/processes/import", source, status=201)
    other_route = "/processes/" + other["id"] + "/chat/stream"
    error(other_route, body, 422, "SCENARIO_PROCESS_MISMATCH")
    error(other_route, {"analysis_id": completed["id"], "message": "KPI?"}, 422, "ANALYSIS_PROCESS_MISMATCH")
    error(route, {**body, "analysis_id": str(uuid4())}, 404, "NOT_FOUND")
    error("/processes/" + str(uuid4()) + "/chat/stream", body, 404, "NOT_FOUND")
    error(route, {**body, "message": " "}, 422, "INVALID_REQUEST")
    error(route, {**body, "history": [{"role": "user", "content": "KPI?"}] * 21}, 422, "INVALID_REQUEST")
    error(route, {**body, "history": [{"role": "system", "content": "KPI?"}]}, 422, "INVALID_REQUEST")
    error(route, {**body, "history": [{"role": "user", "content": "x" * 2001}]}, 422, "INVALID_REQUEST")
    error(route, {**body, "draft": {"step_overrides": []}}, 422, "INVALID_REQUEST")
    assert document(scenario_path) == scenario
    assert document(process_path) == process
    print("SSE PASS: HTTP errors for invalid input and foreign UUIDs, saved process and scenario unchanged.")


if __name__ == "__main__":
    run()
