from __future__ import annotations

import json
import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

with patch.dict(os.environ, {
    "DATABASE_URL": "postgresql://local:local@127.0.0.1:55432/care_compass_local",
    "DB_HOST": "127.0.0.1",
    "DB_PORT": "55432",
    "DB_NAME": "care_compass_local",
    "DB_USER": "local",
    "DB_PASSWORD": "local",
    "PGSSLMODE": "disable",
    "BACKEND_HOST": "127.0.0.1",
    "BACKEND_PORT": "8000",
    "FRONTEND_HOST": "127.0.0.1",
    "FRONTEND_PORT": "5173",
    "CARECOMPASS_SESSION_SECRET": "h1-test-session-secret",
    "CARECOMPASS_LOCAL_DATABASE_ONLY": "true",
    "CARECOMPASS_H1_MODE": "vertex",
    "CARECOMPASS_ENABLE_GEMINI": "false",
    "GOOGLE_GENAI_USE_VERTEXAI": "false",
    "GEMINI_API_KEY": "",
    "NODE_ENV": "development",
}):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient

    from app.auth import issue_token
    from app.config import Settings
    from app.gemini_provider import (
        GeminiAuthorizationError,
        GeminiConfigurationError,
        GeminiInvalidResponse,
        GeminiProviderError,
        GeminiRateLimited,
        GeminiTimedOut,
        _schema_for_gemini,
        generate_structured,
    )
    from app.h1.api import _provider_error_code, create_assessment, router
    from app.h1.classification import assess_context, priority_from_source
    from app.h1.context import assert_patient_access, retrieve_patient_context
    from app.h1.llm import (
        InvalidGeminiReasoning,
        _mock_output,
        _reasoning_payload,
        mock_reasoning,
        vertex_reasoning,
    )
    from app.h1.schemas import AssessmentRequest, H1_REASONING_RESPONSE_SCHEMA


NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)


class FakeCursor:
    def __init__(self, *, patient=None, rows=None):
        self.patient = patient
        self.rows = list(rows or [])
        self.queries = []
        self.params = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=None):
        self.queries.append(str(query))
        self.params.append(params)

    def fetchone(self):
        patient, self.patient = self.patient, None
        return patient

    def fetchall(self):
        return self.rows.pop(0) if self.rows else []


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def transaction(self):
        return self

    def cursor(self, **_kwargs):
        return self._cursor


class H1ClassificationTests(unittest.TestCase):
    def test_only_source_severity_labels_are_classified(self):
        self.assertEqual(priority_from_source("CRITICAL"), "critical")
        self.assertEqual(priority_from_source("High"), "high")
        self.assertEqual(priority_from_source("urgent"), "unspecified")
        self.assertEqual(priority_from_source(None), "unspecified")

    def test_conflicting_register_values_are_unprioritized_and_require_review(self):
        context = {
            "assessment_id": uuid4(),
            "patient": {"patient_id": "SYN-1", "acuity_level": "HIGH", "risk_score": 91},
            "risk_register": [
                {"risk_id": "R-1", "risk_type": "device", "severity": "HIGH", "status": "Open",
                 "observed_at": "2026-12-20T10:00:00Z"},
                {"risk_id": "R-2", "risk_type": " DEVICE ", "severity": "LOW", "status": "Open",
                 "observed_at": None},
            ],
            "therapy_sessions": [
                {"session_id": "T-MISSED", "session_status": "Missed", "scheduled_datetime_utc": "2026-12-20T10:00:00Z"},
                {"session_id": "T-FUTURE", "session_status": "Scheduled", "scheduled_datetime_utc": "2026-12-22T10:00:00Z"},
                {"session_id": "T-DONE", "session_status": "Completed", "scheduled_datetime_utc": "2026-12-19T10:00:00Z"},
            ],
            "device_alarms": [
                {"alarm_id": "A-1", "alarm_type": "monitor", "severity": "CRITICAL",
                 "status": "Open", "triggered_datetime_utc": "2026-12-21T11:00:00Z"},
                {"alarm_id": "A-2", "alarm_type": "monitor", "severity": "HIGH",
                 "status": "Cleared", "triggered_datetime_utc": "2026-12-21T10:00:00Z"},
            ],
            "data_quality_warnings": [],
        }

        result = assess_context(context, assessed_at=NOW)
        risks = [factor for factor in result.factors if factor.category == "recorded_risk"]
        self.assertEqual([factor.priority for factor in risks], ["unspecified", "unspecified"])
        self.assertTrue(all(factor.conflict_detected for factor in risks))
        self.assertEqual([factor.category for factor in result.factors].count("therapy_signal"), 1)
        self.assertEqual([factor.category for factor in result.factors].count("device_signal"), 1)
        self.assertEqual(result.factors[0].priority, "critical")
        self.assertTrue(result.human_review_required)
        self.assertFalse(result.clinical_decision_made)
        self.assertTrue(any("no approved threshold" in warning.lower() for warning in result.data_quality_warnings))
        self.assertIn("risk_score", " ".join(result.data_quality_warnings))

    def test_malformed_timestamp_and_missing_data_are_explicit(self):
        result = assess_context({
            "assessment_id": uuid4(),
            "patient": {"patient_id": "SYN-2", "acuity_level": None, "risk_score": None},
            "risk_register": [{
                "risk_id": "R-3", "risk_type": "unknown", "severity": None,
                "status": None, "observed_at": "not-a-timestamp",
            }],
            "therapy_sessions": [],
            "device_alarms": [],
            "data_quality_warnings": ["Device alarms unavailable."],
        }, assessed_at=NOW)

        self.assertEqual(result.factors[0].priority, "unspecified")
        self.assertEqual(result.factors[0].evidence[0].data_quality, "timestamp_unavailable")
        self.assertIsNone(result.factors[0].evidence[0].observed_at)
        self.assertTrue(any("severity" in warning for warning in result.data_quality_warnings))
        self.assertTrue(any("acuity" in warning.lower() for warning in result.data_quality_warnings))
        self.assertIn("Device alarms unavailable.", result.data_quality_warnings)


class H1ContextTests(unittest.TestCase):
    def setUp(self):
        self.patient = {
            "patient_id": "SYN-NURSE",
            "acuity_level": "MODERATE",
            "risk_score": None,
            "discharge_status": "Active",
        }

    def test_nurse_patient_lookup_is_assignment_scoped(self):
        cursor = FakeCursor(patient=self.patient, rows=[[{"risk_id": "R-1"}], []])
        context = retrieve_patient_context(cursor, {
            "role": "Nurse", "nurseId": "NUR-SYNTHETIC",
        }, "SYN-NURSE", uuid4())

        self.assertEqual(context["patient"]["patient_id"], "SYN-NURSE")
        self.assertIn("assigned_nurse_id=%s", cursor.queries[0])
        self.assertIn("nurse_patient_assignment", cursor.queries[0])
        self.assertEqual(cursor.params[0], ("SYN-NURSE", "NUR-SYNTHETIC", "NUR-SYNTHETIC"))
        self.assertNotIn("device_alarms", " ".join(cursor.queries))

    def test_unassigned_nurse_gets_not_found_without_followup_queries(self):
        cursor = FakeCursor(patient=None)
        with self.assertRaises(HTTPException) as caught:
            assert_patient_access(cursor, {"role": "Nurse", "nurseId": "NUR-OTHER"}, "SYN-NURSE")
        self.assertEqual(getattr(caught.exception, "status_code", None), 404)
        self.assertEqual(len(cursor.queries), 1)


class H1VertexTests(unittest.TestCase):
    def _assessment(self):
        return assess_context({
            "assessment_id": uuid4(),
            "patient": {
                "patient_id": "SYN-SECRET-ID",
                "acuity_level": "HIGH",
                "risk_score": 87,
                "observed_at": "2026-12-20T08:00:00Z",
            },
            "risk_register": [{
                "risk_id": "REC-SECRET-ID",
                "risk_type": "private source narrative",
                "severity": "HIGH",
                "status": "Open",
                "observed_at": "2026-12-20T09:00:00Z",
            }],
            "therapy_sessions": [{
                "session_id": "SESSION-SECRET-ID",
                "session_status": "Missed",
                "scheduled_datetime_utc": "2026-12-20T10:00:00Z",
            }],
            "device_alarms": [{
                "alarm_id": "ALARM-SECRET-ID",
                "alarm_type": "private alarm details",
                "severity": "CRITICAL",
                "status": "Open",
                "triggered_datetime_utc": "2026-12-21T11:00:00Z",
            }],
            "data_quality_warnings": [],
        }, assessed_at=NOW)

    def _settings(self, **overrides):
        values = {
            "carecompass_h1_mode": "vertex",
            "carecompass_enable_gemini": True,
            "google_genai_use_vertexai": True,
            "google_cloud_project": "configured-test-project",
            "google_cloud_location": "configured-test-region",
            "gemini_model": "configured-test-model",
            "gemini_api_key": "",
        }
        values.update(overrides)
        values["gemini_provider_name"] = (
            "vertex" if values["google_genai_use_vertexai"] else "developer_api"
        )
        values["gemini_provider_configured"] = bool(values["gemini_model"].strip()) and (
            bool(values["google_cloud_project"].strip() and values["google_cloud_location"].strip())
            if values["google_genai_use_vertexai"]
            else bool(values["gemini_api_key"].strip())
        )
        return SimpleNamespace(**values)

    def _api_assessment(self, settings):
        cursor = FakeCursor(
            patient={
                "patient_id": "SYN-API",
                "acuity_level": "HIGH",
                "risk_score": 87,
                "discharge_status": "Active",
                "observed_at": "2026-12-20T08:00:00Z",
            },
            rows=[
                [{"risk_id": "R-API", "risk_type": "private text", "severity": "HIGH",
                  "status": "Open", "observed_at": "2026-12-20T09:00:00Z"}],
                [{"session_id": "T-API", "session_status": "Missed",
                  "scheduled_datetime_utc": "2026-12-20T10:00:00Z"}],
                [{"alarm_id": "A-API", "alarm_type": "private text", "severity": "CRITICAL",
                  "status": "Open", "triggered_datetime_utc": "2026-12-21T11:00:00Z"}],
            ],
        )
        connection = FakeConnection(cursor)
        pool = SimpleNamespace(connection=lambda: connection)
        with patch("app.h1.api.get_actor", return_value={"role": "Doctor", "employeeId": "SYN-DOCTOR"}), \
             patch("app.h1.api.get_settings", return_value=settings), \
             patch("app.h1.api.get_db_pool", return_value=pool):
            result = create_assessment(AssessmentRequest(patient_id="SYN-API"), None)
        self.last_api_cursor = cursor
        return result

    @staticmethod
    def _valid_vertex_response(**call):
        payload = json.loads(call["prompt"])
        signals = payload["signals"]
        refs = {item["ref"] for item in signals}
        interpretations = []
        for item in signals:
            code = {
                "recorded_risk": "recorded_risk_severity",
                "recorded_acuity": "recorded_patient_acuity",
                "therapy_signal": (
                    "missed_therapy_session"
                    if item["factor_code"] == "therapy_missed"
                    else "overdue_therapy_session"
                ),
                "device_signal": "active_device_alarm",
            }[item["domain"]]
            citations = item.get("conflict_evidence_refs") or [item["ref"]]
            interpretations.append({
                "factor_ref": item["ref"],
                "reason_code": code,
                "evidence_refs": citations,
            })
        domains = list(dict.fromkeys(item["domain"] for item in signals))
        syntheses = []
        if len(domains) > 1:
            syntheses = [{
                "factor_refs": [
                    next(item["ref"] for item in signals if item["domain"] == domain)
                    for domain in domains
                ],
                "reason_code": "co_occurring_signals_for_joint_human_review",
            }]
        ordered_refs = [
            ref for group in payload["deterministic_priority_groups"] for ref in group["refs"]
        ]
        return json.dumps({
            "factor_interpretations": interpretations,
            "signal_syntheses": syntheses,
            "missing_context_codes": payload["missing_context_codes"],
            "contextual_priority_refs": [ref for ref in ordered_refs if ref in refs],
        })

    def test_api_calls_vertex_when_explicit_vertex_configuration_is_complete(self):
        settings = self._settings()
        calls = {}
        test_case = self

        class FakeTypes:
            GenerateContentConfig = staticmethod(lambda **kwargs: kwargs)

        class FakeModels:
            def generate_content(self, **kwargs):
                calls["request"] = kwargs
                return SimpleNamespace(
                    text=test_case._valid_vertex_response(prompt=kwargs["contents"])
                )

        class FakeClient:
            models = FakeModels()

            def close(self):
                calls["closed"] = True

        client = FakeClient()
        with patch("app.gemini_provider.initialize_vertex_client", return_value=client) as initialize, \
             patch("app.gemini_provider._load_sdk", return_value=(None, FakeTypes)):
            response = self._api_assessment(settings)

        initialize.assert_called_once_with(
            project="configured-test-project",
            location="configured-test-region",
            model="configured-test-model",
            api_key="",
            request_timeout_ms=30_000,
        )
        self.assertEqual(calls["request"]["model"], "configured-test-model")
        self.assertEqual(calls["request"]["config"]["response_mime_type"], "application/json")
        self.assertTrue(calls["closed"])
        self.assertEqual(response.mode, "vertex_ai")
        self.assertEqual(response.provider_status, "available")
        self.assertEqual(response.agent_status, "complete")
        self.assertEqual(response.reasoning.provider, "vertex_ai")
        self.assertTrue(response.reasoning.factor_explanations)
        audit_call = next(
            (query, params)
            for query, params in zip(self.last_api_cursor.queries, self.last_api_cursor.params)
            if "INSERT INTO public.audit_log" in query
        )
        self.assertEqual(audit_call[1][3], "H1_ASSESSMENT_CREATED")
        audit_payload = json.loads(audit_call[1][4])
        self.assertEqual(audit_payload["mode"], "vertex_ai")
        self.assertEqual(audit_payload["agent_status"], "complete")

    def test_mock_mode_is_reported_as_test_only_and_skips_vertex(self):
        settings = self._settings(carecompass_h1_mode="mock")
        with patch("app.h1.llm.generate_structured") as provider_call:
            response = self._api_assessment(settings)

        provider_call.assert_not_called()
        self.assertEqual(response.mode, "mock")
        self.assertEqual(response.provider_status, "mock_mode")
        self.assertEqual(response.agent_status, "test_only")
        self.assertEqual(response.reasoning.provider, "mock")

    def test_missing_vertex_configuration_returns_degraded_not_configured(self):
        settings = self._settings(google_cloud_project="")
        with patch("app.h1.llm.generate_structured") as provider_call:
            response = self._api_assessment(settings)

        provider_call.assert_not_called()
        self.assertEqual(response.mode, "vertex_unavailable")
        self.assertEqual(response.provider_status, "not_configured")
        self.assertEqual(response.agent_status, "degraded")
        self.assertEqual(response.provider_error_code, "configuration_incomplete")
        self.assertIsNone(response.reasoning)

    def test_developer_api_configuration_is_not_used_by_h1(self):
        settings = self._settings(
            google_genai_use_vertexai=False,
            gemini_api_key="synthetic-developer-key",
        )
        with patch("app.h1.llm.generate_structured") as provider_call:
            response = self._api_assessment(settings)

        provider_call.assert_not_called()
        self.assertEqual(response.agent_status, "degraded")
        self.assertEqual(response.provider_error_code, "configuration_incomplete")
        self.assertIsNone(response.reasoning)

    def test_inference_timeout_and_provider_503_are_degraded_not_success(self):
        for exception, expected_code in (
            (GeminiTimedOut("private provider detail"), "timeout"),
            (GeminiProviderError("provider 503 detail"), "provider_unavailable"),
            (GeminiAuthorizationError("private auth detail"), "authentication_failed"),
            (GeminiRateLimited("private quota detail"), "quota_exhausted"),
            (GeminiInvalidResponse("private response detail"), "invalid_response"),
            (GeminiConfigurationError("private configuration detail"), "configuration_incomplete"),
        ):
            with self.subTest(expected_code=expected_code):
                settings = self._settings()
                with patch("app.h1.llm.generate_structured", side_effect=exception):
                    response = self._api_assessment(settings)
                self.assertEqual(response.agent_status, "degraded")
                self.assertEqual(response.provider_status, "unavailable")
                self.assertEqual(response.provider_error_code, expected_code)
                self.assertIsNone(response.reasoning)

    def test_vertex_prompt_contains_only_backend_codes_and_counts(self):
        prompt = json.dumps(_reasoning_payload(self._assessment()), separators=(",", ":"))
        self.assertNotIn("SYN-SECRET-ID", prompt)
        self.assertNotIn("REC-SECRET-ID", prompt)
        self.assertNotIn("SESSION-SECRET-ID", prompt)
        self.assertNotIn("ALARM-SECRET-ID", prompt)
        self.assertNotIn("private source narrative", prompt)
        self.assertNotIn("private alarm details", prompt)
        self.assertIn('"domain":"therapy_signal"', prompt)
        self.assertIn('"source_priority":"critical"', prompt)

    def test_vertex_call_is_attempted_and_reasoning_is_evidence_traceable(self):
        assessment = self._assessment()
        raw = _mock_output(assessment).model_dump_json()
        with patch("app.h1.llm.generate_structured", return_value=raw) as provider_call:
            reasoning = vertex_reasoning(assessment, self._settings())

        provider_call.assert_called_once()
        self.assertEqual(provider_call.call_args.kwargs["project"], "configured-test-project")
        self.assertEqual(provider_call.call_args.kwargs["location"], "configured-test-region")
        self.assertEqual(provider_call.call_args.kwargs["model"], "configured-test-model")
        self.assertEqual(reasoning.provider, "vertex_ai")
        factor_refs = {factor.factor_ref for factor in assessment.factors}
        self.assertEqual(
            {ref for item in reasoning.factor_explanations for ref in item.evidence_refs},
            factor_refs,
        )
        self.assertTrue(reasoning.signal_syntheses)

    def test_unsupported_factor_and_evidence_references_are_rejected(self):
        assessment = self._assessment()
        output = _mock_output(assessment).model_dump()
        output["factor_interpretations"][0]["evidence_refs"] = ["UNSUPPORTED"]
        with patch("app.h1.llm.generate_structured", return_value=json.dumps(output)):
            with self.assertRaises(InvalidGeminiReasoning):
                vertex_reasoning(assessment, self._settings())

    def test_invalid_reason_code_and_missing_context_response_are_rejected(self):
        assessment = self._assessment()
        output = _mock_output(assessment).model_dump()
        output["factor_interpretations"][0]["reason_code"] = "diagnosis"
        with patch("app.h1.llm.generate_structured", return_value=json.dumps(output)):
            with self.assertRaises(InvalidGeminiReasoning):
                vertex_reasoning(assessment, self._settings())

        output = _mock_output(assessment).model_dump()
        output["missing_context_codes"] = []
        with patch("app.h1.llm.generate_structured", return_value=json.dumps(output)):
            with self.assertRaises(InvalidGeminiReasoning):
                vertex_reasoning(assessment, self._settings())

    def test_deterministic_priority_cannot_be_overridden_by_model_order(self):
        assessment = self._assessment()
        output = _mock_output(assessment).model_dump()
        output["contextual_priority_refs"] = [
            factor.factor_ref for factor in reversed(assessment.factors)
        ]
        with patch("app.h1.llm.generate_structured", return_value=json.dumps(output)):
            with self.assertRaises(InvalidGeminiReasoning):
                vertex_reasoning(assessment, self._settings())

    def test_mock_reasoning_is_explicit_and_not_gemini(self):
        reasoning = mock_reasoning(self._assessment())
        self.assertEqual(reasoning.provider, "mock")
        self.assertEqual(reasoning.status, "mock")
        self.assertTrue(reasoning.factor_explanations)

    def test_provider_failures_have_distinct_safe_codes(self):
        self.assertEqual(_provider_error_code(GeminiTimedOut("timeout")), "timeout")
        self.assertEqual(_provider_error_code(GeminiAuthorizationError("denied")), "authentication_failed")
        self.assertEqual(_provider_error_code(GeminiRateLimited("quota")), "quota_exhausted")
        self.assertEqual(_provider_error_code(GeminiConfigurationError("missing")), "configuration_incomplete")
        self.assertEqual(_provider_error_code(GeminiInvalidResponse("invalid")), "invalid_response")
        self.assertEqual(
            _provider_error_code(InvalidGeminiReasoning("H1 reasoning context exceeds its bounded factor limit.")),
            "context_limit",
        )
        self.assertEqual(_provider_error_code(GeminiProviderError("503")), "provider_unavailable")

    def test_mock_mode_is_rejected_for_production_configuration(self):
        with self.assertRaises(ValueError):
            Settings(
                _env_file=None,
                database_url="postgresql://local:local@127.0.0.1:55432/care_compass_local",
                db_host="127.0.0.1",
                db_port=55432,
                db_name="care_compass_local",
                db_user="local",
                db_password="local",
                backend_host="127.0.0.1",
                backend_port=8000,
                frontend_host="127.0.0.1",
                frontend_port=5173,
                pgsslmode="disable",
                carecompass_session_secret="test-session-secret",
                carecompass_local_database_only=True,
                carecompass_h1_mode="mock",
                node_env="production",
                sarah_copilot_idle_ttl_minutes=120,
                sarah_copilot_absolute_ttl_hours=24,
                sarah_copilot_max_messages=40,
                sarah_copilot_max_context_chars=32000,
            )

    def test_vertex_uses_native_google_sdk_and_h1_schema_and_closes_client(self):
        calls = {}

        class FakeTypes:
            GenerateContentConfig = staticmethod(lambda **kwargs: kwargs)

        class FakeModels:
            def generate_content(self, **kwargs):
                calls["request"] = kwargs
                return SimpleNamespace(text=_mock_output(assessment).model_dump_json())

        class FakeClient:
            models = FakeModels()

            def close(self):
                calls["closed"] = True

        client = FakeClient()
        assessment = self._assessment()
        with patch("app.gemini_provider.initialize_vertex_client", return_value=client), \
             patch("app.gemini_provider._load_sdk", return_value=(None, FakeTypes)):
            reasoning = vertex_reasoning(assessment, self._settings())

        self.assertEqual(reasoning.provider, "vertex_ai")
        self.assertEqual(calls["request"]["model"], "configured-test-model")
        self.assertIn('"signals"', calls["request"]["contents"])
        self.assertEqual(calls["request"]["config"]["response_mime_type"], "application/json")
        self.assertEqual(
            calls["request"]["config"]["response_schema"]["properties"].keys(),
            H1_REASONING_RESPONSE_SCHEMA["properties"].keys(),
        )
        self.assertTrue(calls["closed"])

    def test_installed_google_sdk_accepts_h1_response_schema(self):
        from google.genai import types

        schema = _schema_for_gemini(H1_REASONING_RESPONSE_SCHEMA)
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
            temperature=0,
            max_output_tokens=300,
        )
        self.assertEqual(config.response_mime_type, "application/json")
        self.assertEqual(config.response_schema["type"], "object")

    def test_vertex_timeout_is_safely_classified_and_client_closed(self):
        class FakeTypes:
            GenerateContentConfig = staticmethod(lambda **kwargs: kwargs)

        class FakeModels:
            def generate_content(self, **_kwargs):
                raise TimeoutError("do not expose prompt or patient data")

        class FakeClient:
            models = FakeModels()
            closed = False

            def close(self):
                self.closed = True

        client = FakeClient()
        with patch("app.gemini_provider.initialize_vertex_client", return_value=client), \
             patch("app.gemini_provider._load_sdk", return_value=(None, FakeTypes)):
            with self.assertRaises(GeminiTimedOut) as caught:
                generate_structured(
                    project="test-project", location="test-region", model="test-model",
                    system_instruction="Return schema.", prompt="{}", response_schema={},
                    max_transient_retries=0,
                )
        self.assertNotIn("patient data", str(caught.exception))
        self.assertTrue(client.closed)


class H1AuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(router)
        self.client = TestClient(self.app)

    def test_assessment_requires_session_authentication(self):
        response = self.client.post("/api/h1/assessments", json={"patient_id": "SYN-4"})
        self.assertEqual(response.status_code, 401)

    def test_role_without_patient_access_is_denied_before_database_access(self):
        token = issue_token({"role": "Logistics Manager", "employeeId": "SYN-USER"})
        with patch("app.h1.api.get_db_pool", side_effect=AssertionError("database must not be queried")):
            response = self.client.post(
                "/api/h1/assessments",
                json={"patient_id": "SYN-5"},
                headers={"Authorization": f"Bearer {token}"},
            )
        self.assertEqual(response.status_code, 403)

    def test_invalid_assessment_body_is_rejected(self):
        token = issue_token({"role": "Doctor", "employeeId": "SYN-DOCTOR"})
        response = self.client.post(
            "/api/h1/assessments",
            json={"patient_id": "SYN-6", "extra": "not allowed"},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(response.status_code, 422)


class H1ReviewWorkflowTests(unittest.TestCase):
    def test_review_action_is_access_checked_and_audited(self):
        assessment_id = uuid4()

        class ReviewCursor:
            def __init__(self):
                self.results = [
                    {"patient_id": "SYN-REVIEW", "discharge_status": "Active"},
                    {"present": 1},
                ]
                self.calls = []

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def execute(self, query, params=None):
                self.calls.append((str(query), params))

            def fetchone(self):
                return self.results.pop(0)

        class ReviewConnection:
            def __init__(self, cursor):
                self.cursor_value = cursor

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def transaction(self):
                return self

            def cursor(self, **_kwargs):
                return self.cursor_value

        cursor = ReviewCursor()
        connection = ReviewConnection(cursor)
        pool = SimpleNamespace(connection=lambda: connection)
        app = FastAPI()
        app.include_router(router)
        token = issue_token({"role": "Doctor", "employeeId": "SYN-DOCTOR"})

        with patch("app.h1.api.get_db_pool", return_value=pool):
            response = TestClient(app).post(
                f"/api/h1/patients/SYN-REVIEW/assessments/{assessment_id}/review",
                json={"status": "escalation_requested"},
                headers={"Authorization": f"Bearer {token}"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["recorded"])
        audit_call = cursor.calls[-1]
        self.assertIn("INSERT INTO public.audit_log", audit_call[0])
        self.assertEqual(audit_call[1][3], "H1_ESCALATION_REQUESTED")
        self.assertIn(str(assessment_id), audit_call[1][4])

    def test_review_cannot_reference_an_unknown_assessment(self):
        assessment_id = uuid4()

        class ReviewCursor:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def execute(self, *_args):
                pass

            def fetchone(self):
                return None

        class ReviewConnection:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def transaction(self):
                return self

            def cursor(self, **_kwargs):
                return ReviewCursor()

        pool = SimpleNamespace(connection=ReviewConnection)
        app = FastAPI()
        app.include_router(router)
        token = issue_token({"role": "Nurse", "nurseId": "NUR-SYNTHETIC"})
        with patch("app.h1.api.get_db_pool", return_value=pool):
            response = TestClient(app).post(
                f"/api/h1/patients/SYN-REVIEW/assessments/{assessment_id}/review",
                json={"status": "reviewed"},
                headers={"Authorization": f"Bearer {token}"},
            )
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
