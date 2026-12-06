import json
import unittest
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.application.scenarios import get_scenario, patch_scenario, preview_scenario, update_scenario
from app.domain.entities.records import ProcessSnapshot, ScenarioSnapshot
from app.domain.services.scenario import materialize
from app.domain.services.validation import DATASETS, DomainError


class SnapshotStore:
    def __init__(self):
        source = json.loads((DATASETS / "processes/P001.json").read_text(encoding="utf-8"))
        official = json.loads((DATASETS / "scenario_P001_to_be.json").read_text(encoding="utf-8"))
        view = materialize(source, official, [])
        self.process = ProcessSnapshot(UUID(int=1), source["name"], source, {}, {})
        self.row = ScenarioSnapshot(UUID(int=2), self.process.id, None, official["name"], "PARAMETRIC",
                                    view["parameters"], [], view["kpi"], datetime.now(timezone.utc), view["assumptions"])
        self.locked = False
        self.writes = 0

    def get_process(self, id):
        assert id == self.process.id
        return self.process

    def list_scenarios(self, process_id):
        assert process_id == self.process.id
        return [{"id": self.row.id, "name": self.row.name, "updated_at": self.row.updated_at}]

    def get_scenario(self, id, *, lock=False):
        assert id == self.row.id
        self.locked = lock
        return self.row

    def update_scenario(self, id, view):
        assert id == self.row.id and self.locked
        self.writes += 1
        self.row = replace(self.row, parameters=view["parameters"], kpi=view["kpi"], assumptions=view["assumptions"],
                           updated_at=self.row.updated_at + timedelta(microseconds=1))
        return self.row


def change_minutes(view, step_id, minutes):
    overrides = deepcopy(view["parameters"]["step_overrides"])
    next(row for row in overrides if row["step_id"] == step_id)["processing_min"] = minutes
    return {"step_overrides": overrides}


def saving(view):
    return view["comparison"]["delta"]["gross_labor_saving_rub_per_month"]


class ScenarioRevisions(unittest.TestCase):
    def setUp(self):
        self.store = SnapshotStore()
        self.id = self.store.row.id
        self.base = get_scenario(self.store, self.id)

    def assert_stale(self, call, *args):
        with self.assertRaises(DomainError) as caught:
            call(self.store, self.id, *args)
        self.assertEqual((caught.exception.status, caught.exception.code), (409, "SCENARIO_STALE"))

    def test_two_editors_keep_both_steps_after_explicit_refresh(self):
        old = self.base["revision"]
        left = change_minutes(self.base, "s2", 7)
        right = change_minutes(self.base, "s1", 2)
        right_preview = preview_scenario(self.store, self.id, right, old)
        self.assertEqual((right_preview["revision"], saving(right_preview)), (old, 540_000))
        accepted = update_scenario(self.store, self.id, left, old)
        self.assertNotEqual(accepted["revision"], old)
        self.assertEqual(saving(accepted), 540_000)
        self.assert_stale(update_scenario, right, right_preview["revision"])
        self.assertTrue(self.store.locked)
        self.assert_stale(patch_scenario, [], old)
        self.assertTrue(self.store.locked)
        self.assert_stale(preview_scenario, right, old)
        self.assertEqual(self.store.writes, 1)
        fresh = get_scenario(self.store, self.id)
        merged = change_minutes(fresh, "s1", 2)
        preview = preview_scenario(self.store, self.id, merged, fresh["revision"])
        self.assertEqual(saving(preview), 560_000)
        saved = update_scenario(self.store, self.id, merged, preview["revision"])
        self.assertEqual(saved["comparison"], preview["comparison"])

    def test_new_rate_changes_preview_before_second_save(self):
        clean = update_scenario(self.store, self.id, {"reset_overrides": True})
        changes = {"step_overrides": [{"step_id": "s2", "technology": "rules_api", "rationale": "Сверка по API.",
                                      "processing_min": 15, "processing_assumption": "Проверено на пилоте.",
                                      "human_control": "Специалист подтверждает сверку."}]}
        initial = preview_scenario(self.store, self.id, changes, clean["revision"])
        self.assertEqual(saving(initial), 60_000)
        update_scenario(self.store, self.id, {"comparison_context": {"hourly_cost_rub": 600}}, clean["revision"])
        self.assert_stale(update_scenario, changes, initial["revision"])
        latest = get_scenario(self.store, self.id)
        revised = preview_scenario(self.store, self.id, changes, latest["revision"])
        self.assertEqual(saving(revised), 30_000)
        self.assertEqual(update_scenario(self.store, self.id, changes, revised["revision"])["comparison"], revised["comparison"])

    def test_http_scenario_list_and_stale_preview(self):
        from fastapi.testclient import TestClient

        from app.infrastructure.persistence.repository import get_repository
        from app.main import app

        app.dependency_overrides[get_repository] = lambda: self.store
        self.addCleanup(app.dependency_overrides.pop, get_repository)
        client = TestClient(app)
        self.addCleanup(client.close)
        prefix = "/api/v1"
        listing = client.get(f"{prefix}/processes/{self.store.process.id}/scenarios")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()[0]["id"], str(self.id))
        endpoint = f"{prefix}/scenarios/{self.id}"
        preflight = client.options(endpoint, headers={"Origin": "http://localhost:5173",
                                                      "Access-Control-Request-Method": "PATCH",
                                                      "Access-Control-Request-Headers": "X-Scenario-Revision,Content-Type"})
        self.assertEqual(preflight.status_code, 200)
        self.assertIn("x-scenario-revision", preflight.headers["access-control-allow-headers"].lower())
        header = {"X-Scenario-Revision": client.get(endpoint).json()["revision"]}
        changes = {"comparison_context": {"hourly_cost_rub": 600}}
        preview = client.post(endpoint + "/preview", headers=header, json=changes)
        self.assertEqual(preview.status_code, 200)
        saved = client.patch(endpoint, headers=header, json=changes)
        self.assertEqual(saved.status_code, 200)
        self.assertNotEqual(saved.json()["revision"], header["X-Scenario-Revision"])
        for response in (client.patch(endpoint, headers=header, json=changes),
                         client.post(endpoint + "/preview", headers=header, json=changes)):
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.json()["error"]["code"], "SCENARIO_STALE")
        self.assertEqual(self.store.writes, 1)
