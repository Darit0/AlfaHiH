"""Replay semantic fixtures against a disposable Backend over HTTP."""

import argparse
import json
from pathlib import Path

from scripts.smoke import Smoke, metrics


FIXTURES = Path(__file__).parent / "fixtures"


def cases(controls):
    if controls:
        return json.loads((FIXTURES / "semantic-controls.json").read_text(encoding="utf-8"))
    official = FIXTURES / "semantic"
    expectations = json.loads((official / "expectations.json").read_text(encoding="utf-8"))
    return [
        {"name": item["input"], "process": json.loads((official / item["input"]).read_text(encoding="utf-8")),
         "expected": item}
        for item in expectations
    ]


def review(smoke, label, source, expected):
    smoke.sources[label] = source
    path = smoke.process_path(label)
    snapshot = smoke.request("GET", path)
    analysis, states = smoke.analyze(label)
    result = analysis["result"]
    recommendations = result["recommendations"]
    assert "active_share_threshold" in result["criteria"], "Select the Recommendation Engine."
    scenario = smoke.request("POST", path + "/scenarios", {
        "name": "Semantic review", "analysis_id": analysis["id"],
        "recommendation_ids": [item["id"] for item in recommendations],
    }, 201)
    operations = [op for item in recommendations for op in item["proposed_changes"]["operations"]]
    relevant = [op for op in operations if op["step_id"] == expected["step_id"]]
    technologies = [op["technology"] for op in relevant]
    controlled = all(op.get("human_control") for op in relevant)

    active = sum(step["processing_min"] for step in source["steps"])
    waiting = sum(step["waiting_min"] for step in source["steps"])
    hours = active * source["monthly_volume"] / 60
    kpi = {"active_minutes": active, "waiting_minutes": waiting, "cycle_minutes": active + waiting,
           "monthly_labor_hours": hours, "monthly_labor_cost_rub": hours * source["hourly_cost_rub"]}
    for side in ("as_is", "to_be"):
        metrics(scenario["comparison"][side], kpi)
    assert smoke.request("GET", path) == snapshot and snapshot["source_data"] == source, label
    assert scenario["graph"]["edges"] == snapshot["graph"]["edges"], label
    assert [s["step_id"] for s in scenario["graph"]["nodes"]] == [s["step_id"] for s in source["steps"]], label
    assert not analysis["rejected_recommendations"] and not scenario["assumptions"], label
    assert len(scenario["applied_recommendations"]) == len(recommendations), label
    for op in operations:
        assert all(op.get(key) is None for key in ("processing_min", "processing_factor", "waiting_min", "waiting_factor")), label

    signals = [item for item in result["problems"] if expected["step_id"] in item["step_ids"]]
    required = {expected["required_signal"], *expected.get("extra_signals", [])}
    assert required <= {item["type"] for item in signals}, label
    assert next(item for item in source["steps"] if item["step_id"] == expected["step_id"])[
        "automation_policy"] != "manual_only" or not relevant, label
    allowed = set(expected["acceptable_technologies"])
    forbidden = set(expected.get("forbidden_technologies", []))
    if expected["expect_diagnostic_only"]:
        matches = not technologies
    else:
        matches = bool(technologies) and set(technologies) <= allowed
        matches &= controlled or not expected["required_human_control"]
    return {
        "states": states, "signals": signals, "technologies": technologies, "kpi": kpi,
        "expected_match": matches and not forbidden.intersection(technologies),
        "recommendations": recommendations,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url", help="URL of an isolated Backend with Recommendation Engine")
    parser.add_argument("--controls", action="store_true", help="Use the contrast and independent controls")
    parser.add_argument("--record-only", action="store_true", help="Record baseline semantic misses without failing")
    parser.add_argument("--output", type=Path, help="Write full semantic evidence to this JSON file")
    args = parser.parse_args()
    smoke = Smoke(args.base_url)
    results = {}
    for case in cases(args.controls):
        name = case["name"]
        result = review(smoke, name, case["process"], case["expected"])
        results[name] = result
        print(f"{'MATCH' if result['expected_match'] else 'MISS'} {name}: {result['technologies']}")
    if args.output:
        args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return int(not args.record_only and any(not item["expected_match"] for item in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
