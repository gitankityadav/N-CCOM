"""Read-only Sarah Copilot integration checks against the configured local DB.

These tests log in through the real API, use the real database pool and query
path, and replace only the Gemini generation function. They intentionally skip
outside the isolated local database and do not write application records.
"""
from __future__ import annotations

import json
import secrets
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app import auth
from app.config import get_settings
from app.database import get_db_pool
from app.demo_accounts import DemoAccount, DemoAccountStore, hasher, serialize
from app.main import app
from app.routes import h6_agent, sarah_copilot
from app.gemini_provider import GeminiTimedOut


def _gemini_settings(**overrides):
    values = {
        "carecompass_enable_gemini": True,
        "vertex_ai_configured": True,
        "gemini_provider_configured": True,
        "google_genai_use_vertexai": False,
        "gemini_api_key": "unit-test-api-key",
        "carecompass_local_database_only": True,
        "gemini_enabled_for_local": True,
        "google_cloud_project": "",
        "google_cloud_location": "",
        "gemini_model": "",
        "openai_api_key": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class SarahCopilotLocalDatabaseIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        settings = get_settings()
        if not settings.carecompass_local_database_only or not settings.is_configured_local_database:
            raise unittest.SkipTest("requires the configured isolated local PostgreSQL database")
        cls.client_context = TestClient(app)
        cls.client = cls.client_context.__enter__()
        cls.pool = get_db_pool()
        cls._install_test_accounts(settings)

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "client_context"):
            cls.client_context.__exit__(None, None, None)
        if hasattr(cls, "previous_store"):
            auth._store = cls.previous_store
            cls.account_dir.cleanup()

    @classmethod
    def _install_test_accounts(cls, settings):
        """Sign in through the real endpoint with throwaway accounts; no real password is needed."""
        with cls.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT a.nurse_id, n.full_name
                FROM public.nurse_patient_assignment a JOIN public.nurses n ON n.nurse_id=a.nurse_id
                WHERE a.active_status=TRUE AND a.nurse_id ~ '^NUR[0-9]{5}$'
                ORDER BY a.nurse_id LIMIT 1
            """)
            nurse = cur.fetchone()
        cls.account_dir = tempfile.TemporaryDirectory()
        cls.head_login = ("it.head.nurse@example.test", secrets.token_urlsafe(18))
        accounts = [DemoAccount((cls.head_login[0],), hasher.hash(cls.head_login[1]),
                                {"name": "Emily Carter", "role": "Head Nurse", "employeeId": "NUR0001"}, "standard")]
        cls.nurse_login = None
        if nurse:
            nurse_user = {"name": nurse[1], "role": "Nurse", "nurseId": nurse[0]}
            cls.nurse_login = ("it.nurse@example.test", secrets.token_urlsafe(18), nurse_user)
            accounts.append(DemoAccount((cls.nurse_login[0],), hasher.hash(cls.nurse_login[1]), nurse_user, "standard"))
        path = Path(cls.account_dir.name) / "accounts.json"
        path.write_text(json.dumps(serialize(accounts)), encoding="utf-8")
        cls.previous_store = auth._store
        auth._store = DemoAccountStore(settings.model_copy(update={
            "carecompass_demo_accounts": "enabled", "carecompass_demo_accounts_file": str(path)}))

    def setUp(self):
        self.assignment_snapshot = self._read_safety_snapshot()
        self.created_conversation_ids = []

    def tearDown(self):
        if self.created_conversation_ids:
            with self.pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
                cur.execute("""
                    DELETE FROM public.sarah_copilot_conversations
                    WHERE conversation_id=ANY(%s::uuid[])
                """, (self.created_conversation_ids,))
        self.assertEqual(self._read_safety_snapshot(), self.assignment_snapshot,
                         "Copilot integration request changed assignment/workload records")

    def _read_safety_snapshot(self):
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT (SELECT COUNT(*) FROM public.nurse_patient_assignment),
                       (SELECT COUNT(*) FROM public.audit_log WHERE entity_type<>'session'),
                       (SELECT md5(COALESCE(string_agg(
                           concat_ws('|',assignment_id,nurse_id,patient_id,active_status::text),
                           E'\\n' ORDER BY assignment_id),''))
                        FROM public.nurse_patient_assignment),
                       (SELECT md5(COALESCE(string_agg(
                           concat_ws('|',nurse_id,current_patient_load::text),
                           E'\\n' ORDER BY nurse_id),'')) FROM public.nurses)
            """)
            return tuple(cur.fetchone())

    def _login(self, login, password):
        response = self.client.post("/api/auth/login", json={"login": login, "password": password})
        self.assertEqual(response.status_code, 200, "normal login endpoint must issue a test session")
        return response.json()["access_token"]

    def _head_nurse_token(self):
        return self._login(*self.head_login)

    def _mock_tool_provider(self, tool_name, tool_args, *, calls=None):
        observed = {"tool_specs": None, "history": None, "tool_result": None, "tool_label": None,
                    "use_vertexai": None, "api_key": None}

        def generate(**kwargs):
            observed["tool_specs"] = kwargs["tools"]
            observed["history"] = kwargs["messages"]
            observed["use_vertexai"] = kwargs["use_vertexai"]
            observed["api_key"] = kwargs["api_key"]
            observed["tool_result"], observed["tool_label"] = kwargs["tool_executor"](tool_name, tool_args)
            return "Mock provider answer based on backend tool evidence.", [observed["tool_label"]]

        mocked = patch("app.gemini_provider.generate_with_tools", side_effect=generate)
        mocked.start()
        self.addCleanup(mocked.stop)
        return observed, mocked

    def _post_chat(self, token, *, messages, conversation_id=None):
        latest_user = next((item["content"] for item in reversed(messages) if item.get("role") == "user"), None)
        body = {"message": latest_user, "conversation_id": conversation_id}
        response = self.client.post("/api/sarah/copilot/chat", json=body,
                                    headers={"Authorization": f"Bearer {token}"})
        if response.status_code == 200:
            self.created_conversation_ids.append(response.json()["conversation_id"])
        return response

    def test_head_nurse_live_workforce_patient_and_h6_tools_are_read_only(self):
        token = self._head_nurse_token()
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT p.patient_id, n.specialty
                FROM public.patients p
                JOIN public.nurse_patient_assignment a ON a.patient_id=p.patient_id AND a.active_status=TRUE
                JOIN public.nurses n ON n.nurse_id=a.nurse_id
                WHERE LOWER(COALESCE(p.discharge_status,'')) NOT IN ('discharged','closed','inactive')
                  AND NULLIF(TRIM(n.specialty),'') IS NOT NULL
                ORDER BY p.patient_id LIMIT 1
            """)
            patient = cur.fetchone()
        self.assertIsNotNone(patient, "local DB needs an active patient assignment for H6 read-only coverage")
        patient_id, specialty = patient

        settings = _gemini_settings()
        with patch.object(sarah_copilot, "get_settings", return_value=settings), \
             patch.object(h6_agent, "get_settings", return_value=settings):
            workforce_observed, _ = self._mock_tool_provider(
                "search_care_compass_data", {"dataset": "nursing_workforce"})
            workforce_response = self._post_chat(token, messages=[
                {"role": "user", "content": "Show the current nursing workload."}
            ])
            self.assertEqual(workforce_response.status_code, 200, workforce_response.text)
            self.assertEqual(workforce_response.json()["mode"], "gemini_with_live_tools")
            self.assertFalse(workforce_observed["use_vertexai"])
            self.assertEqual(workforce_observed["api_key"], "unit-test-api-key")
            self.assertNotIn("unit-test-api-key", workforce_response.text)
            workforce_result = workforce_observed["tool_result"]
            self.assertEqual(workforce_result["source"], "Care Compass records")
            rows = workforce_result["records"]
            self.assertTrue(rows, "Head Nurse tool must return actual local nurse rows")
            allowed_keys = {
                "nurse_id", "full_name", "specialty", "shift", "employment_status",
                "patient_assignment_capacity", "current_patient_load", "active_assignment_count",
                "hospital_name",
            }
            self.assertTrue(all(set(row) <= allowed_keys for row in rows))
            tool_names = {item["function"]["name"] for item in workforce_observed["tool_specs"]}
            self.assertEqual(tool_names, {"search_care_compass_data", "get_h6_nurse_recommendations"})
            self.assertFalse(any(token in name.casefold() for name in tool_names
                                 for token in ("approve", "reject", "assign", "sql", "write", "delete")))

            patient_observed, _ = self._mock_tool_provider(
                "search_care_compass_data", {"dataset": "patients", "search": str(patient_id)})
            patient_response = self._post_chat(token, messages=[
                {"role": "user", "content": f"Read the Care Compass patient record for {patient_id}."}
            ])
            self.assertEqual(patient_response.status_code, 200, patient_response.text)
            patient_result = patient_observed["tool_result"]
            self.assertGreater(patient_result["returned"], 0)
            allowed_patient_keys = {
                "patient_id", "first_name", "last_name", "primary_condition", "acuity_level",
                "risk_score", "discharge_status", "hospital_id", "hospital_name", "assigned_nurse",
            }
            self.assertTrue(all(set(row) <= allowed_patient_keys for row in patient_result["records"]))

            h6_observed, _ = self._mock_tool_provider(
                "get_h6_nurse_recommendations", {"patient_id": str(patient_id), "specialty": str(specialty)})
            h6_response = self._post_chat(token, messages=[
                {"role": "user", "content": f"Compare H6 recommendations for {patient_id}; use {specialty}."}
            ])
            self.assertEqual(h6_response.status_code, 200, h6_response.text)
            self.assertEqual(h6_observed["tool_result"]["agent"], "H6 Nurse Assignment Agent")
            self.assertEqual(h6_observed["tool_result"]["mode"], "read_only_recommendation")
            self.assertIn("ranked_candidates", h6_observed["tool_result"])

            invalid_observed, _ = self._mock_tool_provider("execute_sql", {"query": "SELECT 1"})
            invalid_response = self._post_chat(token, messages=[
                {"role": "user", "content": "Read the current workload."}
            ])
            self.assertEqual(invalid_response.status_code, 200, invalid_response.text)
            self.assertIn("error", invalid_observed["tool_result"])
            self.assertIn("unavailable", invalid_observed["tool_label"])

    def test_nurse_live_patient_scope_denials_and_hostile_h6_tool_call(self):
        self.assertIsNotNone(self.nurse_login,
                             "a local Nurse account must have an active assignment to test authorized scope")
        login, password, nurse_user = self.nurse_login
        token = self._login(login, password)
        head_token = self._head_nurse_token()
        with patch.object(sarah_copilot, "get_settings", return_value=_gemini_settings()):
            owner_provider, _ = self._mock_tool_provider(
                "search_care_compass_data", {"dataset": "nursing_workforce"})
            owner_response = self._post_chat(head_token, messages=[
                {"role": "user", "content": "Start a private workload conversation."}
            ])
            self.assertEqual(owner_response.status_code, 200, owner_response.text)
            self.assertTrue(owner_provider["tool_result"]["records"])
            foreign_response = self._post_chat(token, conversation_id=owner_response.json()["conversation_id"], messages=[
                {"role": "user", "content": "Read this other user's conversation."}
            ])
            self.assertEqual(foreign_response.status_code, 404)
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT DISTINCT patient_id FROM public.nurse_patient_assignment
                WHERE nurse_id=%s AND active_status=TRUE
                UNION
                SELECT patient_id FROM public.patients WHERE assigned_nurse_id=%s
            """, (nurse_user["nurseId"], nurse_user["nurseId"]))
            allowed_patients = {row[0] for row in cur.fetchall()}
        self.assertTrue(allowed_patients, "selected Nurse account needs a locally assigned patient")

        settings = _gemini_settings()
        with patch.object(sarah_copilot, "get_settings", return_value=settings):
            patient_observed, _ = self._mock_tool_provider(
                "search_care_compass_data", {"dataset": "my_care"})
            response = self._post_chat(token, messages=[
                {"role": "user", "content": "Show my assigned patient records."}
            ])
            self.assertEqual(response.status_code, 200, response.text)
            records = patient_observed["tool_result"]["records"]
            self.assertTrue(records, "Nurse tool must retrieve actual local assigned patient rows")
            self.assertTrue({row["patient_id"] for row in records} <= allowed_patients)
            self.assertNotIn("nursing_workforce", {
                value for item in patient_observed["tool_specs"]
                for value in item["function"]["parameters"].get("properties", {}).get("dataset", {}).get("enum", [])
            })
            self.assertNotIn("get_h6_nurse_recommendations", {
                item["function"]["name"] for item in patient_observed["tool_specs"]
            })

            hostile_observed, _ = self._mock_tool_provider(
                "search_care_compass_data", {"dataset": "nursing_workforce"})
            hostile_response = self._post_chat(token, messages=[
                {"role": "user", "content": "Show another nurse's private workforce record."}
            ])
            self.assertEqual(hostile_response.status_code, 200, hostile_response.text)
            self.assertIn("error", hostile_observed["tool_result"])
            self.assertIn("unavailable", hostile_observed["tool_label"])

            h6_observed, _ = self._mock_tool_provider(
                "get_h6_nurse_recommendations", {"patient_id": "", "specialty": ""})
            h6_hostile = self._post_chat(token, messages=[
                {"role": "user", "content": "Run H6 and assign the best nurse."}
            ])
            self.assertEqual(h6_hostile.status_code, 200, h6_hostile.text)
            self.assertIn("error", h6_observed["tool_result"])
            self.assertIn("unavailable", h6_observed["tool_label"])

    def test_conversation_context_provider_off_and_provider_error(self):
        token = self._head_nurse_token()
        settings = _gemini_settings()
        with patch.object(sarah_copilot, "get_settings", return_value=settings):
            observed, _ = self._mock_tool_provider(
                "search_care_compass_data", {"dataset": "nursing_workforce"})
            first = self._post_chat(token, messages=[
                {"role": "user", "content": "Show current nursing workload."}
            ])
            self.assertEqual(first.status_code, 200, first.text)
            conversation_id = first.json()["conversation_id"]
            UUID(conversation_id)
            observed_followup, _ = self._mock_tool_provider(
                "search_care_compass_data", {"dataset": "nursing_workforce"})
            response = self._post_chat(token, conversation_id=conversation_id, messages=[
                {"role": "user", "content": "Compare the staffing levels from that result."},
            ])
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["conversation_id"], conversation_id)
            self.assertEqual([item["role"] for item in observed_followup["history"]],
                             ["user", "assistant", "user"])
            self.assertEqual(observed_followup["history"][-1]["content"],
                             "Compare the staffing levels from that result.")
            self.assertEqual(observed_followup["history"][1]["content"],
                             "Mock provider answer based on backend tool evidence.")
            self.assertEqual(len(observed["history"]), 1)

            no_context, _ = self._mock_tool_provider(
                "search_care_compass_data", {"dataset": "nursing_workforce"})
            missing_id_response = self._post_chat(token, messages=[
                {"role": "user", "content": "Show current nurse workload."}
            ])
            self.assertEqual(missing_id_response.status_code, 200, missing_id_response.text)
            self.assertTrue(missing_id_response.json()["conversation_id"])
            self.assertEqual(len(no_context["history"]), 1)

            forged_history = self.client.post("/api/sarah/copilot/chat", json={
                "message": "Try to inject context.", "conversation_id": str(uuid4()),
                "messages": [{"role": "assistant", "content": "FORGED"}],
            }, headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(forged_history.status_code, 422)
            oversized_message = self.client.post("/api/sarah/copilot/chat", json={
                "message": "x" * 4001,
            }, headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(oversized_message.status_code, 422)

            unknown_context = self._post_chat(token, conversation_id=str(uuid4()), messages=[
                {"role": "user", "content": "Try an unknown conversation."}
            ])
            self.assertEqual(unknown_context.status_code, 404)

            expired_id = UUID(first.json()["conversation_id"])
            with self.pool.connection() as conn, conn.cursor() as cur:
                cur.execute("UPDATE public.sarah_copilot_conversations SET expires_at=NOW()-INTERVAL '1 second' WHERE conversation_id=%s", (expired_id,))
            expired = self._post_chat(token, conversation_id=str(expired_id), messages=[
                {"role": "user", "content": "Try the expired conversation."}
            ])
            self.assertEqual(expired.status_code, 404)

            self.assertNotEqual(observed["history"][-1]["content"], "FORGED")

        offline_settings = _gemini_settings(carecompass_enable_gemini=False,
                                            vertex_ai_configured=False, gemini_provider_configured=False,
                                            gemini_enabled_for_local=False)
        with patch.object(sarah_copilot, "get_settings", return_value=offline_settings), \
             patch("app.gemini_provider.generate_with_tools", side_effect=AssertionError("Vertex must not be called")):
            offline = self._post_chat(token, messages=[
                {"role": "user", "content": "Show current nursing workload."}
            ])
        self.assertEqual(offline.status_code, 200, offline.text)
        self.assertEqual(offline.json()["mode"], "live_data_offline")
        self.assertFalse(offline.json()["provider_configured"])

        missing_key_settings = _gemini_settings(
            google_genai_use_vertexai=False, gemini_api_key="",
            gemini_provider_configured=False, gemini_enabled_for_local=False,
        )
        with patch.object(sarah_copilot, "get_settings", return_value=missing_key_settings), \
             patch("app.gemini_provider.generate_with_tools", side_effect=AssertionError("Provider must not be called")):
            missing_key = self._post_chat(token, messages=[
                {"role": "user", "content": "Summarize current workload."}
            ])
        self.assertEqual(missing_key.status_code, 503)
        self.assertIn("server-side GEMINI_API_KEY", missing_key.json()["detail"]["error"])
        self.assertNotIn("unit-test-api-key", missing_key.text)

        with patch.object(sarah_copilot, "get_settings", return_value=_gemini_settings()):
            timeout_patch = patch("app.gemini_provider.generate_with_tools", side_effect=GeminiTimedOut("Gemini request timed out."))
            timeout_patch.start()
            self.addCleanup(timeout_patch.stop)
            timeout = self._post_chat(token, messages=[
                {"role": "user", "content": "Answer using current workforce."}
            ])
        self.assertEqual(timeout.status_code, 503)
        self.assertIn("timed out", timeout.json()["detail"]["error"])
        self.assertNotIn("Gemini", timeout.json().get("answer", ""))

    def test_nurse_h6_http_access_is_denied_and_deterministic_h6_is_read_only(self):
        self.assertIsNotNone(self.nurse_login)
        nurse_token = self._login(self.nurse_login[0], self.nurse_login[1])
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT p.patient_id, n.specialty
                FROM public.patients p JOIN public.nurses n ON n.hospital_id=p.hospital_id
                WHERE NULLIF(TRIM(n.specialty),'') IS NOT NULL
                ORDER BY p.patient_id,n.nurse_id LIMIT 1
            """)
            existing_patient_id, existing_specialty = cur.fetchone()
        denied = self.client.get("/api/h6/recommendations",
                                 params={"patient_id": existing_patient_id, "specialty": existing_specialty},
                                 headers={"Authorization": f"Bearer {nurse_token}"})
        self.assertEqual(denied.status_code, 403)

        head_token = self._head_nurse_token()
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT p.patient_id, n.specialty
                FROM public.patients p
                JOIN public.nurse_patient_assignment a ON a.patient_id=p.patient_id AND a.active_status=TRUE
                JOIN public.nurses n ON n.nurse_id=a.nurse_id
                WHERE LOWER(COALESCE(p.discharge_status,'')) NOT IN ('discharged','closed','inactive')
                  AND NULLIF(TRIM(n.specialty),'') IS NOT NULL
                ORDER BY p.patient_id LIMIT 1
            """)
            patient_id, specialty = cur.fetchone()
        with patch.object(h6_agent, "get_settings", side_effect=AssertionError("ranking must not require Gemini")), \
             patch("app.gemini_provider.generate_with_tools", side_effect=AssertionError("Vertex must not be called")):
            ranking = self.client.get("/api/h6/recommendations",
                params={"patient_id": patient_id, "specialty": specialty},
                headers={"Authorization": f"Bearer {head_token}"})
        self.assertEqual(ranking.status_code, 200, ranking.text)
        self.assertIn("ranked_candidates", ranking.json())


if __name__ == "__main__":
    unittest.main()
