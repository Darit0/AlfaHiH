"""Live HTTP checks for the chat proposal flow with chat_proposal_probe enabled."""

import json
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from chat_smoke import API, DATASETS, document, error, events, request, wait_analysis


def ask(route, step_id, minutes, *, proposal=True, mode="normal", scenario_id=None):
    query = {"step_id": step_id, "processing_min": minutes, "processing_assumption": "Гипотеза пользователя для пилота.",
             "mode": mode}
    payload = {"message": json.dumps(query, ensure_ascii=False)}
    if scenario_id is not None:
        payload["scenario_id"] = scenario_id
    if proposal:
        payload["supports_proposals"] = True
    with request(route, payload) as response:
        return list(events(response))


def card(frames):
    assert [kind for kind, _ in frames] == ["token", "proposal", "done"], frames
    assert frames[-1] == ("done", {})
    return frames[1][1]


def confirm(id, proposal_id, body=None):
    address = f"{API}/scenarios/{id}/chat-proposals/{proposal_id}/confirm"
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urlopen(Request(address, method="POST", data=data,
                             headers={"Content-Type": "application/json"}), timeout=10) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        with exc:
            return exc.code, json.load(exc)


def patch(path, changes):
    with urlopen(Request(API + path, method="PATCH", data=json.dumps(changes).encode(),
                         headers={"Content-Type": "application/json"}), timeout=10) as response:
        return json.load(response)


def expect_error(result, status, code):
    assert result[0] == status and result[1]["error"]["code"] == code, result


def view_step(view, id):
    return next(step for step in view["graph"]["nodes"] if step["step_id"] == id)


def step_override(view, id):
    return next(step for step in view["parameters"]["step_overrides"] if step["step_id"] == id)


def run():
    source = json.loads((DATASETS / "processes/P001.json").read_text())
    target = json.loads((DATASETS / "scenario_P001_to_be.json").read_text())
    target.setdefault("comparison_context", {})
    process = document("/processes/import", source, status=201)
    process_path = "/processes/" + process["id"]
    route = process_path + "/chat/stream"
    scenario = document(process_path + "/scenarios", target, status=201)
    id = scenario["id"]
    path = "/scenarios/" + id
    step_id = next(step["step_id"] for step in source["steps"] if step["automation_policy"] == "human_review")
    next_minutes = view_step(scenario, step_id)["processing_min"] + 7

    assert [kind for kind, _ in ask(route, step_id, next_minutes, proposal=False, scenario_id=id)] == ["token", "done"]
    assert ask(route, step_id, next_minutes, mode="bypass", scenario_id=None)[-1][1]["code"] == "CHAT_SCENARIO_REQUIRED"
    assert [kind for kind, _ in ask(route, step_id, next_minutes, mode="fail", scenario_id=id)] == ["token", "error"]
    manual = next(step["step_id"] for step in source["steps"] if step["automation_policy"] == "manual_only")
    forbidden = ask(route, manual, next_minutes, mode="bypass", scenario_id=id)
    assert [kind for kind, _ in forbidden] == ["token", "error"]
    assert forbidden[-1][1]["code"] == "MANUAL_TIME_FIXED"
    unknown = ask(route, "nonexistent-step", next_minutes, mode="bypass", scenario_id=id)
    assert unknown[-1][1]["code"] == "UNKNOWN_STEP", unknown
    error(route, {"supports_proposals": "true", "message": "KPI?"}, 422, "INVALID_REQUEST")
    assert document(path) == scenario
    print("PASS: text-only legacy, invalid/missing context, provider failure, manual_only, preview without write")

    stale = card(ask(route, step_id, next_minutes, scenario_id=id))
    assert stale["before"] == view_step(scenario, step_id)["processing_min"]
    assert stale["after"] == next_minutes
    patch(path, {"comparison_context": {"monthly_volume": 999}})
    patch(path, {"comparison_context": {}})
    expect_error(confirm(id, stale["proposal_id"]), 409, "CHAT_PROPOSAL_STALE")
    assert document(path) == scenario
    print("PASS: stale even after scenario settings changed and reverted")

    proposal = card(ask(route, step_id, next_minutes, scenario_id=id))
    other = document("/processes/import", source, status=201)
    foreign = document("/processes/" + other["id"] + "/scenarios", target, status=201)
    expect_error(confirm(foreign["id"], proposal["proposal_id"]), 404, "CHAT_PROPOSAL_NOT_FOUND")
    expect_error(confirm(id, str(uuid4())), 404, "CHAT_PROPOSAL_NOT_FOUND")
    expect_error(confirm(id, proposal["proposal_id"], {"processing_min": 1}), 422, "CHAT_CONFIRM_BODY")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(lambda _: confirm(id, proposal["proposal_id"]), range(2)), key=lambda result: result[0])
    assert results[0][0] == 200
    expect_error(results[1], 409, "CHAT_PROPOSAL_USED")
    data = results[0][1]
    assert data["comparison"] == proposal["comparison"]
    changed = step_override(data, step_id)
    previous = step_override(scenario, step_id)
    unchanged = lambda item: {key: value for key, value in item.items()
                              if key not in {"processing_min", "processing_factor", "processing_assumption"}}
    assert unchanged(changed) == unchanged(previous)
    assert changed["processing_min"] == proposal["after"]
    assert changed["processing_assumption"] == proposal["assumption"]
    assert document(path) == data
    assert document(process_path) == process
    assert document("/scenarios/" + foreign["id"]) == foreign
    print(f"PASS: foreign/unknown ID, no override body, one write on concurrent confirmation, As-Is unchanged; "
          f"{proposal['before']} → {proposal['after']} min, cycle {proposal['comparison']['to_be']['cycle_minutes']} min")

    contenders = [card(ask(route, step_id, next_minutes + offset, scenario_id=id)) for offset in (1, 2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        competing = list(pool.map(lambda item: confirm(id, item["proposal_id"]), contenders))
    winner = next((index for index, result in enumerate(competing) if result[0] == 200), None)
    assert winner is not None, competing
    expect_error(competing[1 - winner], 409, "CHAT_PROPOSAL_STALE")
    assert document(path)["comparison"] == contenders[winner]["comparison"]
    assert document(process_path) == process
    print("PASS: two different cards on the same revision race; row lock permits one winner")

    analysis = wait_analysis(process_path)
    recommendation = next(item for item in analysis["result"]["recommendations"]
                          if any(operation["step_id"] == step_id
                                 for operation in item["proposed_changes"]["operations"]))
    from_analysis = document(process_path + "/scenarios", {
        "name": "Проверка происхождения", "analysis_id": analysis["id"], "recommendation_ids": [recommendation["id"]],
    }, status=201)
    derived_id = from_analysis["id"]
    assert from_analysis["assumptions"] == []
    assert from_analysis["comparison"]["to_be"] == from_analysis["comparison"]["as_is"]
    proposal = card(ask(route, step_id, view_step(from_analysis, step_id)["processing_min"] + 1,
                        scenario_id=derived_id))
    status, saved = confirm(derived_id, proposal["proposal_id"])
    assert status == 200 and saved["applied_recommendations"] == from_analysis["applied_recommendations"]
    assert {item["metric"]: item["origin"] for item in saved["assumptions"] if item["step_id"] == step_id} == {
        "processing_min": "user",
    }
    assert document("/scenarios/" + derived_id)["assumptions"] == saved["assumptions"]
    adjusted_context = patch("/scenarios/" + derived_id, {"comparison_context": {"monthly_volume": 999}})
    assert adjusted_context["assumptions"] == saved["assumptions"]
    print("PASS: technology selection preserves source times; the explicit user assumption survives GET and context edits")


if __name__ == "__main__":
    run()
