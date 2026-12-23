"""M1 regression tests: H6 bypass closure, role enforcement, audit actors, error hygiene.

Requests go through the real FastAPI app with real signed session tokens. The
database is replaced by a recording fake, so refused requests can be shown to
reach no SQL at all. No test touches the local PostgreSQL cluster.
"""
from __future__ import annotations

import copy
import unittest
from contextlib import ExitStack, contextmanager
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import auth, permissions
from app.main import app
from app.routes import automation, data, h6_agent, mutations, scenarios

LEAK = "password=hunter2 relation secret_table"
HEAD_NURSE = {"name": "Emily Carter", "role": "Head Nurse", "employeeId": "NUR0001"}
NURSE = {"name": "Sophia Jones", "role": "Nurse", "nurseId": "NUR00017"}
LOGISTICS = {"name": "Daniel Brooks", "role": "Logistics Manager", "email": "logistics.daniel.brooks@carecompass.com"}
IOT_OPERATOR = {"name": "Bedside IoT Monitor", "role": "IoT Device Operator", "email": "iot.device@carecompass.com"}
ADMIN = {"name": "Test Administrator", "role": "Administrator", "email": "admin@example.test"}


def bearer(user: dict, **extra) -> dict:
    return {"Authorization": "Bearer " + auth.issue_token(user), **extra}


class FakeCursor:
    def __init__(self, responder):
        self.responder = responder
        self.calls: list[tuple[str, object]] = []
        self._last = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=None):
        text = query if isinstance(query, str) else str(query)
        self.calls.append((text, params))
        self._last = self.responder(text, params)

    def fetchone(self):
        value = self._last
        if isinstance(value, list):
            return value[0] if value else None
        return value

    def fetchall(self):
        value = self._last
        if value is None:
            return []
        return value if isinstance(value, list) else [value]


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    @contextmanager
    def transaction(self):
        yield self

    def cursor(self, **_):
        return self._cursor

    def execute(self, query, params=None):
        self._cursor.execute(query, params)

    def commit(self):
        pass


class FakePool:
    def __init__(self, responder=lambda *_: None, fail_with: Exception | None = None):
        self.cursor = FakeCursor(responder)
        self.fail_with = fail_with
        self.connections = 0

    @contextmanager
    def connection(self):
        self.connections += 1
        if self.fail_with is not None:
            raise self.fail_with
        yield FakeConnection(self.cursor)

    def sql_containing(self, fragment: str):
        return [params for text, params in self.cursor.calls if fragment in text]


class SecurityTestCase(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, raise_server_exceptions=False)

    def tearDown(self):
        self.client.close()

    @contextmanager
    def database(self, pool: FakePool):
        with ExitStack() as stack:
            for module in (data, mutations, scenarios, automation, h6_agent):
                stack.enter_context(patch.object(module, "get_db_pool", return_value=pool))
            yield pool

    def assertNoLeak(self, response):
        self.assertNotIn("hunter2", response.text)
        self.assertNotIn("secret_table", response.text)
        self.assertNotIn("reason", response.text)


class PolicyTests(unittest.TestCase):
    def test_policy_grants_no_h6_controlled_field_to_any_role(self):
        policy = permissions.load_policy()
        controlled = policy["h6_controlled_fields"]
        for role, tables in policy["table_update"].items():
            for table, fields in tables.items():
                blocked = controlled.get(table, [])
                self.assertNotIn("*", blocked, f"{role} may update H6-owned {table}")
                self.assertFalse(set(fields) & set(blocked), f"{role} may update H6 fields on {table}")

    def test_policy_loader_rejects_a_policy_that_reopens_the_bypass(self):
        unsafe = copy.deepcopy(permissions.load_policy())
        unsafe["table_update"]["Head Nurse"]["patients"] = ["discharge_status", "assigned_nurse_id"]
        with self.assertRaises(permissions.PolicyError):
            permissions._validate(unsafe)
        unsafe = copy.deepcopy(permissions.load_policy())
        unsafe["table_update"]["Administrator"]["nurse_patient_assignment"] = ["active_status"]
        with self.assertRaises(permissions.PolicyError):
            permissions._validate(unsafe)

    def test_policy_only_names_real_tables(self):
        policy = permissions.load_policy()
        for role, tables in policy["table_read"].items():
            self.assertTrue(set(tables) <= set(data.TABLES) | {"*"}, role)

    def test_actor_label_uses_session_claims_only(self):
        self.assertEqual(permissions.actor_label(HEAD_NURSE), "Emily Carter (NUR0001)")
        self.assertEqual(permissions.actor_label(NURSE), "Sophia Jones (NUR00017)")
        self.assertEqual(permissions.actor_label({"role": "Technician"}), "Technician")


class DataReadTests(SecurityTestCase):
    def test_unauthenticated_reads_are_rejected(self):
        with self.database(FakePool()) as pool:
            for path in ("/api/data/patients", "/api/tables", "/api/summary"):
                self.assertEqual(self.client.get(path).status_code, 401, path)
        self.assertEqual(pool.connections, 0)

    def test_iot_operator_cannot_read_audit_log_or_clinical_tables(self):
        with self.database(FakePool()) as pool:
            for table in ("audit_log", "risk_register", "logistics_shipments"):
                response = self.client.get(f"/api/data/{table}", headers=bearer(IOT_OPERATOR))
                self.assertEqual(response.status_code, 403, table)
        self.assertEqual(pool.connections, 0)

    def test_logistics_manager_reads_logistics_but_not_patients(self):
        def responder(text, _params):
            return [{"attname": "shipment_id"}] if "pg_index" in text else [{"shipment_id": "SHP-1"}]

        with self.database(FakePool(responder)):
            denied = self.client.get("/api/data/patients", headers=bearer(LOGISTICS))
            allowed = self.client.get("/api/data/logistics_shipments", headers=bearer(LOGISTICS))
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.json()["rows"], [{"shipment_id": "SHP-1"}])

    def test_unknown_role_is_denied_by_default(self):
        visitor = {"name": "Visitor", "role": "Visitor", "email": "visitor@example.test"}
        with self.database(FakePool()) as pool:
            response = self.client.get("/api/data/hospitals", headers=bearer(visitor))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(pool.connections, 0)

    def test_table_list_is_scoped_to_the_signed_in_role(self):
        response = self.client.get("/api/tables", headers=bearer(LOGISTICS))
        self.assertEqual(response.status_code, 200)
        tables = response.json()["tables"]
        self.assertIn("logistics_shipments", tables)
        self.assertNotIn("patients", tables)
        self.assertNotIn("audit_log", tables)
        head_nurse_tables = self.client.get("/api/tables", headers=bearer(HEAD_NURSE)).json()["tables"]
        self.assertEqual(set(head_nurse_tables), {
            "hospitals", "patients", "nurses", "resilience_alerts", "therapy_episodes",
            "therapy_sessions", "nurse_patient_assignment", "intervention_cases", "risk_register",
        })


class H6BypassTests(SecurityTestCase):
    def test_no_role_can_patch_h6_controlled_assignment_fields(self):
        attempts = [
            (HEAD_NURSE, "patients/PAT000001", {"assigned_nurse_id": "NUR00002"}),
            (HEAD_NURSE, "patients/PAT000001", {"assigned_nurse_id": "NUR00002", "discharge_status": "Active"}),
            (HEAD_NURSE, "nurses/NUR00002", {"current_patient_load": 0}),
            (HEAD_NURSE, "nurse_patient_assignment/NPA-1", {"active_status": False}),
            (ADMIN, "patients/PAT000001", {"assigned_nurse_id": "NUR00002"}),
            (ADMIN, "nurse_patient_assignment/NPA-1", {"active_status": True}),
            (LOGISTICS, "patients/PAT000001", {"assigned_nurse_id": "NUR00002"}),
            (IOT_OPERATOR, "patients/PAT000001", {"assigned_nurse_id": "NUR00002"}),
        ]
        with self.database(FakePool()) as pool:
            for user, path, body in attempts:
                response = self.client.patch(f"/api/data/{path}", json=body, headers=bearer(user))
                self.assertEqual(response.status_code, 409, (user["role"], path, body))
                self.assertIn("H6", response.json()["detail"]["error"])
        self.assertEqual(pool.connections, 0, "a refused assignment change must not reach the database")

    def test_non_nursing_roles_cannot_patch_nursing_or_device_records(self):
        attempts = [
            (LOGISTICS, "patients/PAT000001", {"discharge_status": "Discharged"}),
            (LOGISTICS, "therapy_sessions/TS-1", {"session_status": "Missed"}),
            (IOT_OPERATOR, "medical_devices/DEV-1", {"operational_status": "Offline"}),
            (IOT_OPERATOR, "risk_register/RSK-1", {"status": "Closed"}),
            (HEAD_NURSE, "logistics_shipments/SHP-1", {"shipment_status": "Delivered"}),
        ]
        with self.database(FakePool()) as pool:
            for user, path, body in attempts:
                response = self.client.patch(f"/api/data/{path}", json=body, headers=bearer(user))
                self.assertEqual(response.status_code, 403, (user["role"], path))
        self.assertEqual(pool.connections, 0)

    def test_patch_audit_actor_comes_from_session_not_client_header(self):
        before = {"patient_id": "PAT000001", "discharge_status": "Active"}
        after = {"patient_id": "PAT000001", "discharge_status": "Observation"}

        def responder(text, _params):
            if "FOR UPDATE" in text:
                return before
            if "RETURNING" in text:
                return after
            return None

        with self.database(FakePool(responder)) as pool:
            response = self.client.patch(
                "/api/data/patients/PAT000001",
                json={"discharge_status": "Observation"},
                headers=bearer(HEAD_NURSE, **{"X-User-Name": "Mallory", "X-User-Role": "Administrator"}),
            )
        self.assertEqual(response.status_code, 200, response.text)
        audit = pool.sql_containing("INSERT INTO audit_log")
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0][6], "Emily Carter (NUR0001)")
        self.assertNotIn("Mallory", str(pool.cursor.calls))

    def test_h6_rejection_audit_records_the_signed_in_actor(self):
        def responder(text, _params):
            if "FROM public.patients" in text:
                return {"hospital_id": "HOSP-1"}
            if "FROM public.nurses" in text:
                return {"nurse_id": "NUR00002", "specialty": "Cardiology", "hospital_id": "HOSP-1"}
            return None

        with self.database(FakePool(responder)) as pool:
            response = self.client.post(
                "/api/h6/recommendations/PAT000001/reject",
                json={"nurse_id": "NUR00002", "specialty": "Cardiology", "reason": "test"},
                headers=bearer(HEAD_NURSE, **{"X-User-Name": "Mallory"}),
            )
        self.assertEqual(response.status_code, 200, response.text)
        audit = pool.sql_containing("INSERT INTO public.audit_log")
        self.assertEqual(audit[0][6], "Emily Carter (NUR0001)")
        self.assertEqual(response.json()["actor"], "Emily Carter (NUR0001)")

    def test_h6_audit_helper_is_not_hardcoded_to_one_name(self):
        pool = FakePool()
        cursor = pool.cursor
        h6_agent._audit(cursor, {"name": "Another Head Nurse", "role": "Head Nurse", "employeeId": "NUR9999"},
                        "patients", "PAT000001", "TEST", {}, {})
        self.assertEqual(cursor.calls[0][1][6], "Another Head Nurse (NUR9999)")


class MutationPermissionTests(SecurityTestCase):
    def test_record_creation_requires_a_policy_grant(self):
        with self.database(FakePool()) as pool:
            for user, table in ((IOT_OPERATOR, "resilience_alerts"), (NURSE, "risk_register"),
                                (LOGISTICS, "risk_register"), (HEAD_NURSE, "work_orders")):
                response = self.client.post(f"/api/data/{table}", json={"x": 1}, headers=bearer(user))
                self.assertEqual(response.status_code, 403, (user["role"], table))
        self.assertEqual(pool.connections, 0)

    def test_shipment_event_recorded_by_is_taken_from_session(self):
        def responder(text, _params):
            if "information_schema.columns" in text:
                return [{"column_name": c} for c in ("shipment_event_id", "shipment_id", "event_status", "recorded_by")]
            if "RETURNING" in text:
                return {"shipment_event_id": "SHE-1"}
            return None

        with self.database(FakePool(responder)) as pool:
            response = self.client.post(
                "/api/data/shipment_events",
                json={"shipment_event_id": "SHE-1", "shipment_id": "SHP-1", "event_status": "Delayed", "recorded_by": "Mallory"},
                headers=bearer(LOGISTICS),
            )
        self.assertEqual(response.status_code, 201, response.text)
        insert = pool.sql_containing("INSERT INTO")[0]
        self.assertIn("Daniel Brooks (logistics.daniel.brooks@carecompass.com)", insert)
        self.assertNotIn("Mallory", insert)

    def test_logistics_transition_denies_iot_operator_and_audits_session_actor(self):
        with self.database(FakePool()) as pool:
            denied = self.client.post("/api/logistics/shipments/SHP-1/transition",
                                      json={"shipment_status": "Delayed", "distribution_center_id": "DC-1"},
                                      headers=bearer(IOT_OPERATOR))
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(pool.connections, 0)

        def responder(text, _params):
            if "FROM logistics_shipments" in text:
                return {"shipment_id": "SHP-1", "distribution_center_id": "DC-1", "supply_category": "Oxygen", "quantity": 1}
            if "FROM distribution_centers" in text:
                return {"distribution_center_id": "DC-1", "operational_status": "Operational"}
            if "UPDATE logistics_shipments" in text:
                return {"shipment_id": "SHP-1", "shipment_status": "Delayed"}
            return None

        with self.database(FakePool(responder)) as pool:
            response = self.client.post("/api/logistics/shipments/SHP-1/transition",
                                        json={"shipment_status": "Delayed", "distribution_center_id": "DC-1"},
                                        headers=bearer(LOGISTICS, **{"X-User-Name": "Mallory"}))
        self.assertEqual(response.status_code, 200, response.text)
        expected = "Daniel Brooks (logistics.daniel.brooks@carecompass.com)"
        self.assertIn(expected, pool.sql_containing("INSERT INTO shipment_events")[0])
        self.assertIn(expected, pool.sql_containing("INSERT INTO audit_log")[0])
        self.assertNotIn("Mallory", str(pool.cursor.calls))

    def test_automation_acknowledgement_ignores_client_supplied_actor(self):
        def responder(text, _params):
            return {"event_id": 7, "event_status": "Acknowledged"} if "UPDATE public.automation_events" in text else None

        with self.database(FakePool(responder)) as pool:
            response = self.client.post("/api/automation/events/7/acknowledge?actor=Mallory", headers=bearer(LOGISTICS))
        self.assertEqual(response.status_code, 200, response.text)
        params = pool.sql_containing("UPDATE public.automation_events")[0]
        self.assertEqual(params[0], "Daniel Brooks (logistics.daniel.brooks@carecompass.com)")

    def test_automation_is_closed_to_roles_outside_the_policy(self):
        with self.database(FakePool()) as pool:
            for user in (IOT_OPERATOR, HEAD_NURSE):
                self.assertEqual(self.client.get("/api/automation/events", headers=bearer(user)).status_code, 403)
                self.assertEqual(self.client.post("/api/automation/run", headers=bearer(user)).status_code, 403)
        self.assertEqual(pool.connections, 0)


class ScenarioTests(SecurityTestCase):
    def test_scenario_endpoints_require_a_session_and_permitted_role(self):
        with self.database(FakePool()) as pool:
            self.assertEqual(self.client.get("/api/scenarios").status_code, 401)
            self.assertEqual(self.client.get("/api/scenarios", headers=bearer(NURSE)).status_code, 403)
            self.assertEqual(self.client.get("/api/scenarios/SCN1", headers=bearer(IOT_OPERATOR)).status_code, 403)
            self.assertEqual(self.client.post("/api/scenarios/SCN2/execute", headers=bearer(LOGISTICS)).status_code, 403)
            self.assertEqual(self.client.post("/api/scenarios/SCN4/execute", headers=bearer(IOT_OPERATOR)).status_code, 403)
            listing = self.client.get("/api/scenarios", headers=bearer(LOGISTICS))
        self.assertEqual(pool.connections, 0)
        flags = {row["scenario_id"]: row["can_execute"] for row in listing.json()}
        self.assertEqual(flags, {"SCN1": True, "SCN2": False, "SCN3": False, "SCN4": False, "SCN5": False})

    def test_scn2_refuses_to_override_a_live_assignment_made_outside_the_scenario(self):
        def responder(text, _params):
            if "FROM therapy_sessions" in text:
                return {"session_id": "TS-SCN2", "patient_id": "PAT-SCN2"}
            if "COALESCE(scenario_id, '') <>" in text:
                return {"?column?": 1}
            if "FROM nurse_patient_assignment" in text:
                return [{"assignment_id": "A-OLD", "nurse_id": "N-OLD", "active_status": False}]
            return None

        pool = FakePool(responder)
        with self.assertRaises(scenarios.ScenarioValidationError) as caught:
            scenarios.execute_scn2(pool.cursor, "SCN2")
        self.assertIn("H6", str(caught.exception))
        self.assertFalse(any(text.lstrip().startswith("UPDATE") for text, _ in pool.cursor.calls))

    def test_scenario_audit_rows_name_the_signed_in_actor(self):
        pool = FakePool(lambda *_: None)
        token = scenarios._scenario_actor.set("Test Administrator (admin@example.test)")
        try:
            scenarios.write_scenario_audit(pool.cursor, "SCN1", "shipment", "SHP-1", "Test", "a", "b")
        finally:
            scenarios._scenario_actor.reset(token)
        insert = pool.sql_containing("INSERT INTO audit_log")[0]
        self.assertIn("Test Administrator (admin@example.test) via scenario engine", insert)

    def test_unexpected_scenario_failure_hides_internal_detail(self):
        with self.database(FakePool(fail_with=RuntimeError(LEAK))):
            response = self.client.post("/api/scenarios/SCN1/execute", headers=bearer(LOGISTICS))
        self.assertEqual(response.status_code, 500)
        self.assertNoLeak(response)


class ErrorHygieneTests(SecurityTestCase):
    def test_database_failures_return_generic_messages(self):
        requests = [
            ("get", "/api/iot/config", IOT_OPERATOR, None),
            ("get", "/api/nurse-leave", NURSE, None),
            ("get", "/api/device/messages", NURSE, None),
            ("patch", "/api/nurse-leave/LV-1/decision", HEAD_NURSE, {"decision": "approved"}),
            ("post", "/api/iot/qr-token", IOT_OPERATOR, {"patient_id": "PAT000001"}),
        ]
        with self.database(FakePool(fail_with=RuntimeError(LEAK))):
            for method, path, user, body in requests:
                response = getattr(self.client, method)(path, headers=bearer(user), **({"json": body} if body else {}))
                self.assertEqual(response.status_code, 500, path)
                self.assertNoLeak(response)

    def test_automation_scan_failure_hides_exception_text(self):
        with patch.object(automation, "run_automation_scan", side_effect=RuntimeError(LEAK)):
            response = self.client.post("/api/automation/run", headers=bearer(LOGISTICS))
        self.assertEqual(response.status_code, 500)
        self.assertNoLeak(response)

    def test_invalid_leave_dates_do_not_echo_parser_errors(self):
        with self.database(FakePool()) as pool:
            response = self.client.post("/api/nurse-leave", headers=bearer(NURSE), json={
                "cover_nurse_id": "NUR00002", "leave_start": "<script>", "leave_end": "2026-12-20"})
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("<script>", response.text)
        self.assertEqual(pool.connections, 0)


class SessionVersusPermissionStatusTests(SecurityTestCase):
    """A signed-in role without access gets 403, so the browser keeps its session (M1.1 IoT crash)."""

    def test_bedside_messages_without_qr_token(self):
        with self.database(FakePool()) as pool:
            anonymous = self.client.get("/api/device/messages?patient_id=PAT000004")
            operator = self.client.get("/api/device/messages?patient_id=PAT000004", headers=bearer(IOT_OPERATOR))
            logistics = self.client.get("/api/device/messages?patient_id=PAT000004", headers=bearer(LOGISTICS))
        self.assertEqual(anonymous.status_code, 401)
        self.assertEqual(operator.status_code, 403)
        self.assertEqual(logistics.status_code, 403)
        self.assertEqual(pool.connections, 0, "refused requests must not query the database")

    def test_bedside_messages_still_allow_nursing_sessions(self):
        with self.database(FakePool(lambda *_: [])) as pool:
            response = self.client.get("/api/device/messages", headers=bearer(NURSE))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(pool.sql_containing("assigned_nurse_id = %s")[0], ["NUR00017"])

    def test_iot_config_refuses_roles_without_iot_access_with_403(self):
        with self.database(FakePool()) as pool:
            anonymous = self.client.get("/api/iot/config")
            logistics = self.client.get("/api/iot/config", headers=bearer(LOGISTICS))
        self.assertEqual(anonymous.status_code, 401)
        self.assertEqual(logistics.status_code, 403)
        self.assertEqual(pool.cursor.calls, [], "refused requests must not query the database")


if __name__ == "__main__":
    unittest.main()
