"""Public acceptance against a running backend: python scripts/smoke.py [BASE_URL]."""

import argparse
import json
import math
import time
from copy import deepcopy
from functools import cached_property
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

DATASETS = Path(__file__).resolve().parents[1] / "datasets"
MINUTES = ("active_minutes", "waiting_minutes", "cycle_minutes")
MONTHLY = ("monthly_labor_hours", "monthly_labor_cost_rub")
EXPERT_CASES = {"P09", "P10", "P14", "P15"}


def read_fixture(path):
    return json.loads((DATASETS / path).read_bytes())


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def metrics(actual, expected):
    for field, value in expected.items():
        received = actual[field]
        if value is None:
            check(received is None, f"{field}: expected null, received {received!r}")
            continue
        tolerance = 0.01 if field in MONTHLY or field.endswith(("_hours_saved", "_per_month")) else 0.0001
        check(math.isclose(received, value, rel_tol=0, abs_tol=tolerance),
              f"{field}: expected {value}, received {received}")


class Smoke:
    def __init__(self, base_url):
        self.api = f"{base_url.rstrip('/')}/api/v1"
        self.oracle = read_fixture("tests/expected_public_metrics.json")
        self.sources = {name: read_fixture(f"processes/{name}.json") for name in ("P001", "P002", "P003")}
        self.official = read_fixture("scenario_P001_to_be.json")
        self.processes = {}
        self.analyses = {}

    def request(self, method, path, body=None, status=200):
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        request = Request(self.api + path, data=data, method=method,
                          headers={"Content-Type": "application/json"})
        try:
            response = urlopen(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            received = response.status
            raw = response.read()
        check(received == status, f"{method} {path}: expected HTTP {status}, got {received}: "
              f"{raw.decode(errors='replace')[:500]}")
        payload = json.loads(raw)
        if status >= 400:
            error = payload["error"]
            check(error["code"] and error["message"] and "details" in error,
                  f"Missing error details: {payload!r}")
        return payload

    def import_process(self, source):
        return self.request("POST", "/processes/import", source, 201)

    def process_path(self, name):
        if name not in self.processes:
            self.processes[name] = self.import_process(self.sources[name])
        return f"/processes/{self.processes[name]['id']}"

    def analyze(self, name):
        if name in self.analyses:
            return self.analyses[name]
        analysis = self.request("POST", self.process_path(name) + "/analyses", {"goals": []}, 202)
        states = [analysis["status"]]
        check(states[0] == "PENDING", f"HTTP 202 did not acknowledge a pending analysis: {analysis!r}")
        path = f"/analyses/{analysis['id']}"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            current = self.request("GET", path)
            status = current["status"]
            if status != states[-1]:
                states.append(status)
            if status in {"COMPLETED", "FAILED"}:
                check(status == "COMPLETED", f"{path}: {states}, error: {current.get('error_message')}")
                self.analyses[name] = (current, states)
                return self.analyses[name]
            check(status in {"PENDING", "PROCESSING"}, f"{path}: unexpected status {status}")
            time.sleep(0.2)
        raise AssertionError(f"{path}: analysis timed out with states {states}")

    def create_scenario(self, changes=None, status=201):
        document = deepcopy(self.official)
        if changes is not None:
            document["scenario_id"] = f"smoke-{uuid4()}"
            document.update(changes)
        return self.request("POST", self.process_path("P001") + "/scenarios", document, status)

    @cached_property
    def official_scenario(self):
        return self.create_scenario()

    @staticmethod
    def node(graph, step_id):
        return next(node for node in graph["nodes"] if node["step_id"] == step_id)

    @staticmethod
    def show(kpi):
        return ", ".join(f"{field}={kpi[field]:.6g}" for field in MINUTES + MONTHLY)

    def check_context(self, field, value, multiplier):
        scenario = self.create_scenario({})
        path = f"/scenarios/{scenario['id']}"
        self.request("PATCH", path, {"comparison_context": {field: value}})
        actual = self.request("GET", path + "/comparison")
        for state in ("as_is", "to_be"):
            expected = self.oracle[f"P001_{state}"].copy()
            expected["monthly_labor_cost_rub"] *= multiplier
            if field == "monthly_volume":
                expected["monthly_labor_hours"] *= multiplier
            metrics(actual[state], expected)
        check(actual["effective_context"][field] == value, f"Bad active context: {actual!r}")
        self.request("PATCH", path, {"reset_context": True})
        reset = self.request("GET", path + "/comparison")
        for state in ("as_is", "to_be"):
            metrics(reset[state], self.oracle[f"P001_{state}"])
        return f"{field}={value}, both states match the recalculated oracle; reset restored both"

    def p01(self):
        snapshot = self.request("GET", self.process_path("P001"))
        source = self.sources["P001"]
        check(snapshot["source_data"] == source, "Source snapshot differs from P001.json")
        graph = snapshot["graph"]
        expected_edges = [(step["step_id"], target) for step in source["steps"] for target in step["next_steps"]]
        check(graph["nodes"] == source["steps"], "Graph nodes differ from the ordered source steps")
        check([(edge["source"], edge["target"]) for edge in graph["edges"]] == expected_edges,
              "Graph edges differ from next_steps")
        return f"HTTP 201 then 200, {len(graph['nodes'])} ordered nodes and {len(graph['edges'])} source edges"

    def p02(self):
        actual = self.request("GET", self.process_path("P001") + "/kpi")
        metrics(actual, self.oracle["P001_as_is"])
        return self.show(actual)

    def p03(self):
        scenario = self.official_scenario
        path = f"/scenarios/{scenario['id']}"
        actual = self.request("GET", path + "/comparison")
        for state in ("as_is", "to_be", "delta"):
            metrics(actual[state], self.oracle[f"P001_{state}"])
        metrics(self.request("GET", path + "/kpi"), self.oracle["P001_to_be"])
        source = self.request("GET", self.process_path("P001"))
        check(source["source_data"] == self.sources["P001"], "As-Is was modified")
        check(scenario["graph"]["edges"] == source["graph"]["edges"], "To-Be changed edges")
        def immutable_steps(graph):
            return [{key: value for key, value in node.items() if key not in {"processing_min", "waiting_min"}}
                    for node in graph["nodes"]]

        check(immutable_steps(scenario["graph"]) == immutable_steps(source["graph"]),
              "To-Be changed step identities, order or immutable fields")
        decisions = scenario["step_decisions"]
        check([item["step_id"] for item in decisions] == [step["step_id"] for step in source["graph"]["nodes"]],
              "Technology decisions do not cover every step")
        check(all(item["rationale"].strip() for item in decisions), "A step decision lacks a rationale")
        check(scenario["assumptions"] and all(item["origin"] == "user" for item in scenario["assumptions"]),
              "Official scenario assumptions lack user provenance")
        return f"{self.show(actual['to_be'])}; gross saving={actual['delta']['gross_labor_saving_rub_per_month']:.2f} RUB"

    def p04(self):
        value = self.sources["P001"]["monthly_volume"]
        return self.check_context("monthly_volume", value * 2, 2)

    def p05(self):
        rate = self.sources["P001"]["hourly_cost_rub"]
        return self.check_context("hourly_cost_rub", rate * 1.25, 1.25)

    def invalid_process(self, field, value):
        invalid = deepcopy(self.sources["P001"])
        invalid["steps"][0][field] = value
        error = self.request("POST", "/processes/import", invalid, 422)["error"]
        return f"HTTP 422 {error['code']}: {error['message']}"

    def p06(self):
        return self.invalid_process("processing_min", -1)

    def p07(self):
        return self.invalid_process("next_steps", ["not-a-step"])

    def p08(self):
        actual = self.request("GET", self.process_path("P002") + "/kpi")
        metrics(actual, self.oracle["P002_as_is"])
        return self.show(actual)

    def p09(self):
        actual = self.request("GET", self.process_path("P003") + "/kpi")
        metrics(actual, self.oracle["P003_as_is"])
        analysis, states = self.analyze("P003")
        result = analysis["result"]
        recommendations = result["recommendations"]
        reason = result.get("no_improvement_reason")
        check(result["criteria"], "Analysis does not disclose its criteria")
        check(recommendations or (reason and reason.strip()), "Empty analysis lacks an explanation")
        return f"{self.show(actual)}; states={' → '.join(states)}, recommendations={len(recommendations)}, reason={reason}"

    def p10(self):
        source_step = next(step for step in self.sources["P001"]["steps"] if step["automation_policy"] == "manual_only")
        override = next(item for item in self.official["step_overrides"] if item["step_id"] == source_step["step_id"])
        self.create_scenario({"step_overrides": [{**override, "technology": "rules_api"}]}, 422)
        self.create_scenario({"step_overrides": [{**override, "processing_min": source_step["processing_min"] / 2}]}, 422)
        organizational = {
            **override, "waiting_factor": 0.9,
            "waiting_assumption": "Пересмотреть график обработки очереди. Это не автоматизация выполнения согласования.",
        }
        del organizational["waiting_min"]
        valid = self.create_scenario({"step_overrides": [organizational]})
        node = self.node(valid["graph"], source_step["step_id"])
        check(math.isclose(node["waiting_min"], source_step["waiting_min"] * 0.9),
              "Organizational waiting reduction was not applied")
        self.create_scenario({"step_overrides": [
            {**organizational, "waiting_assumption": "Автоматизация выполнения согласования."}
        ]}, 422)
        self.create_scenario({"step_overrides": [
            {**override, "rationale": "Робот автоматически согласует заявку."}
        ]}, 422)
        self.create_scenario({"step_overrides": [
            {**override, "processing_assumption": "Автоматизация выполнения согласования."}
        ]}, 422)
        analysis, states = self.analyze("P001")
        manual_steps = {step["step_id"]: step for step in self.sources["P001"]["steps"]
                        if step["automation_policy"] == "manual_only"}
        for operation in self.operations(analysis):
            if (source := manual_steps.get(operation["step_id"])) is not None:
                check(operation["technology"] in {"manual", "none"}, f"Automated manual step: {operation!r}")
                check(operation.get("processing_min") in (None, source["processing_min"])
                      and operation.get("processing_factor") in (None, 1), f"Changed manual active time: {operation!r}")
        return (f"HTTP 422 for automation, reduced active time and automated execution hypothesis; "
                f"organizational waiting accepted, states={' → '.join(states)}")

    def p11(self):
        override = self.official["step_overrides"][0]
        error = self.create_scenario({"step_overrides": [{**override, "processing_factor": 0.5}]}, 422)["error"]
        return f"HTTP 422 {error['code']}: {error['message']}"

    def p12(self):
        source_step = next(step for step in self.sources["P001"]["steps"] if step["automation_policy"] == "human_review")
        override = next(item for item in self.official["step_overrides"] if item["step_id"] == source_step["step_id"])
        override = {key: value for key, value in override.items() if key != "processing_min"}
        override["processing_factor"] = 0.5
        scenario = self.create_scenario({"step_overrides": [override]})
        expected = source_step["processing_min"] * 0.5
        value = self.node(scenario["graph"], override["step_id"])["processing_min"]
        check(value == expected, f"Initial factor produced {value} instead of {expected}")
        operation = {**override, "op": "update_step"}
        path = f"/scenarios/{scenario['id']}/patches"
        for _ in range(2):
            patched = self.request("POST", path, {"operations": [operation]})
            value = self.node(patched["graph"], override["step_id"])["processing_min"]
            check(value == expected, f"Repeated factor produced {value} instead of {expected}")
        return f"original={source_step['processing_min']}, factor=0.5, resulting minutes={value} after two repeated patches"

    def p13(self):
        override = self.official["step_overrides"][0]
        unknown = {**override, "step_id": "not-a-step"}
        invalid = ({"step_overrides": [unknown]}, {"step_overrides": [override, override]}, {"process_id": "not-P001"})
        codes = [self.create_scenario(body, 422)["error"]["code"] for body in invalid]
        path = f"/scenarios/{self.official_scenario['id']}"
        before = self.request("GET", path)
        mixed = [{**item, "op": "update_step"} for item in ({**override, "processing_min": 0}, unknown)]
        self.request("POST", path + "/patches", {"operations": mixed}, 422)
        check(self.request("GET", path) == before, "Rejected patch changed persisted state")
        return f"three HTTP 422 errors ({', '.join(codes)}); rejected mixed patch was atomic"

    @staticmethod
    def operations(analysis):
        for recommendation in analysis["result"]["recommendations"]:
            yield from recommendation["proposed_changes"]["operations"]

    def p14(self):
        step_ids = {step["step_id"] for step in self.sources["P001"]["steps"]
                    if step["automation_policy"] == "human_review"}
        override = next(item for item in self.official["step_overrides"] if item["step_id"] in step_ids)
        no_control = {key: value for key, value in override.items() if key != "human_control"}
        self.create_scenario({"step_overrides": [no_control]}, 422)
        autonomy = "Система автоматически принимает финальное решение без проверки человеком."
        for control in (autonomy,
                        "Система автоматически принимает финальное решение, сотрудник не утверждает его.",
                        "The system automatically makes the final decision."):
            self.create_scenario({"step_overrides": [{**override, "human_control": control}]}, 422)
        self.create_scenario({"step_overrides": [override]})
        mandatory_review = "Результат нельзя передавать без проверки ответственным исполнителем."
        self.create_scenario({"step_overrides": [{**override, "human_control": mandatory_review}]})
        analysis, _ = self.analyze("P001")
        automated = [operation for operation in self.operations(analysis)
                     if operation["step_id"] in step_ids and operation["technology"] not in {"manual", "none"}]
        for operation in automated:
            check(bool(operation.get("human_control", "").strip()), f"Control description missing: {operation!r}")
        return f"official control accepted, missing or explicitly autonomous control rejected; analyzer has {len(automated)} automated candidates"

    def p15(self):
        override = self.official["step_overrides"][0]
        missing = {key: value for key, value in override.items() if key != "waiting_assumption"}
        self.create_scenario({"step_overrides": [missing]}, 422)
        dependent = "Ожидание сокращается автоматически, потому что сокращается активная работа."
        self.create_scenario({"step_overrides": [{**override, "waiting_assumption": dependent}]}, 422)
        active_only = {key: value for key, value in override.items() if key not in {"waiting_min", "waiting_assumption"}}
        scenario = self.create_scenario({"step_overrides": [active_only]})
        metrics(scenario["kpi"], {"waiting_minutes": self.oracle["P001_as_is"]["waiting_minutes"]})
        analysis, _ = self.analyze("P001")
        changes = [operation for operation in self.operations(analysis)
                   if operation.get("waiting_min") is not None or operation.get("waiting_factor") is not None]
        for operation in changes:
            check(bool(operation.get("waiting_assumption", "").strip()), f"Waiting assumption missing: {operation!r}")
        return f"missing or explicitly dependent waiting assumption rejected; active-only waiting unchanged; analyzer has {len(changes)} waiting hypotheses"

    def p16(self):
        scenario = self.create_scenario({})
        path = f"/scenarios/{scenario['id']}"
        before = self.request("GET", path)
        edit = {"comparison_context": {"monthly_volume": 1}}
        preview = self.request("POST", path + "/preview", edit)
        check(preview["comparison"]["effective_context"]["monthly_volume"] == 1, "Preview ignored the requested volume")
        check(self.request("GET", path) == before, "Preview wrote persistent scenario state")
        self.request("PATCH", path, edit)
        self.request("PATCH", path, {"reset_overrides": True, "reset_context": True})
        actual = self.request("GET", path + "/comparison")
        metrics(actual["as_is"], self.oracle["P001_as_is"])
        metrics(actual["to_be"], self.oracle["P001_as_is"])
        metrics(actual["delta"], {key: 0 for key in self.oracle["P001_delta"]})
        snapshot = self.request("GET", self.process_path("P001"))
        check(snapshot["source_data"] == self.sources["P001"], "Reset changed the source snapshot")
        return "preview changed effective context without writing; reset restored source KPI and left original JSON intact"

    def end_to_end(self):
        process_path = self.process_path("P001")
        analysis, states = self.analyze("P001")
        check(analysis["preview"] and analysis["preview"]["applied_recommendations"],
              "Completed analysis lacks a calculated recommendation preview")
        accepted = analysis["preview"]["applied_recommendations"][0]
        selection = {"name": "Smoke recommendation", "analysis_id": analysis["id"],
                     "recommendation_ids": [accepted["id"]]}
        scenario = self.request("POST", process_path + "/scenarios", selection, 201)
        check(scenario["analysis_id"] == analysis["id"] and scenario["applied_recommendations"] == [accepted],
              "Selection did not persist the requested recommendation")
        operation = next(item for item in self.operations(analysis) if item["step_id"] in accepted["step_ids"])
        changed_metrics = [
            metric for metric in ("processing", "waiting")
            if any(operation.get(f"{metric}_{field}") is not None for field in ("min", "factor"))
        ]
        if changed_metrics:
            check(scenario["assumptions"] and all(item["origin"] == "ml" for item in scenario["assumptions"]),
                  "Selected analyzer assumptions lost their provenance")
        else:
            metrics(scenario["kpi"], self.oracle["P001_as_is"])
            check(not scenario["assumptions"], "A technology-only recommendation introduced time assumptions")
        rejected = self.request("POST", process_path + "/scenarios", {**selection, "recommendation_ids": []}, 201)
        check(not rejected["applied_recommendations"], "Explicit rejection applied recommendations")
        metrics(rejected["kpi"], self.oracle["P001_as_is"])
        adjusted = {key: value for key, value in operation.items() if value is not None}
        metric = next(iter(changed_metrics), "processing")
        adjusted.pop(f"{metric}_min", None)
        adjusted[f"{metric}_factor"] = 1
        adjusted[f"{metric}_assumption"] = "Пользователь зафиксировал исходное время для проверки пилота."
        patched = self.request("POST", f"/scenarios/{scenario['id']}/patches", {"operations": [adjusted]})
        check(any(item["origin"] == "user" and item["step_id"] == adjusted["step_id"]
                  for item in patched["assumptions"]), "Manual correction lost user provenance")
        snapshot = self.request("GET", process_path)
        check(snapshot["source_data"] == self.sources["P001"],
              "Recommendation workflow changed the As-Is snapshot")
        original = self.node(snapshot["graph"], adjusted["step_id"])
        current = self.node(patched["graph"], adjusted["step_id"])
        check(current[f"{metric}_min"] == original[f"{metric}_min"], "Correction did not restore original minutes")
        return f"poll {' → '.join(states)}, preview, selected recommendation, explicit rejection, user correction, intact As-Is"

    def synthetic(self):
        source = {
            "process_id": f"generated-{uuid4()}", "name": "Synthetic smoke process",
            "monthly_volume": 12, "hourly_cost_rub": 90,
            "steps": [{"step_id": "a", "name": "Follow-up", "role": "Agent", "action_type": "other",
                       "processing_min": 0, "waiting_min": 2, "automation_policy": "allow", "next_steps": []}],
        }
        process = self.import_process(source)
        step = {"step_id": "a", "technology": "none", "rationale": "Keep the original action",
                "waiting_factor": 1.5, "waiting_assumption": "Test a longer service queue"}
        body = {"scenario_id": "queue-test", "process_id": source["process_id"],
                "name": "Longer service queue", "step_overrides": [step]}
        scenario = self.request("POST", f"/processes/{process['id']}/scenarios", body, 201)
        comparison = self.request("GET", f"/scenarios/{scenario['id']}/comparison")
        metrics(comparison["as_is"], {"active_minutes": 0, "waiting_minutes": 2, "cycle_minutes": 2,
                                      "monthly_labor_hours": 0, "monthly_labor_cost_rub": 0})
        metrics(comparison["to_be"], {"active_minutes": 0, "waiting_minutes": 3, "cycle_minutes": 3,
                                      "monthly_labor_hours": 0, "monthly_labor_cost_rub": 0})
        metrics(comparison["delta"], {"active_reduction_percent": None, "cycle_saved_per_case_min": -1,
                                      "cycle_reduction_percent": -50, "gross_labor_saving_rub_per_month": 0})
        return "single step without error_rate, waiting 2 → 3, active reduction null, cycle reduction −50%"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url", nargs="?", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    smoke = Smoke(args.base_url)
    expectations = (
        "P001.json imports with six ordered nodes and five valid links",
        "P001 As-Is matches the official metric oracle",
        "official P001 To-Be and deltas match the oracle, graph topology and As-Is stay intact",
        "double P001 monthly volume, compare both states and reset",
        "increase P001 hourly rate by 25%, compare both states and reset",
        "negative P001 processing_min rejected with a schema error",
        "unknown P001 next_steps target rejected with a logical error",
        "P002 JSON import and metrics match the official oracle",
        "P003 numerical baseline and reasoned recommendations or explanation",
        "manual-only automation and active reduction rejected; organizational waiting hypotheses reviewed separately",
        "processing_min and processing_factor cannot be used together",
        "repeated factor uses original 18 minutes, resulting in 9 minutes every time",
        "unknown or duplicate step and foreign process_id rejected, mixed patch atomic",
        "human-review automation requires a concrete verification mechanism",
        "waiting reduction requires a separate hypothesis; active-only edits preserve waiting",
        "preview makes no persistent writes; reset recovers As-Is and original context",
    )
    cases = [(f"P{index:02}", expectation, getattr(smoke, f"p{index:02}"))
             for index, expectation in enumerate(expectations, 1)]
    cases.append(("E2E", "analyze, preview, accept or reject a recommendation, then correct a parameter",
                  smoke.end_to_end))
    cases.append(("SYNTHETIC", "single step, zero active time, increased waiting", smoke.synthetic))
    failures = 0
    for case, expected, run in cases:
        try:
            actual = run()
        except (URLError, TimeoutError) as error:
            print(f"{case} BLOCKED | expected: {expected} | actual: {error}", flush=True)
            failures += 1
        except (AssertionError, KeyError, ValueError, StopIteration, TypeError) as error:
            print(f"{case} FAIL | expected: {expected} | actual: {error!r}", flush=True)
            failures += 1
        else:
            status = "PASS (technical); BLOCKED (expert review)" if case in EXPERT_CASES else "PASS"
            print(f"{case} {status} | expected: {expected} | actual: {actual}", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
