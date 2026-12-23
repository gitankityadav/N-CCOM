import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import HTTPException, Response

from app.routes import h6_agent, sarah_copilot


def _request():
    return SimpleNamespace()


class VertexH6Tests(unittest.TestCase):
    def test_deterministic_h6_ranking_remains_available_without_vertex(self):
        ranking = {"ranked_candidates": [], "excluded_candidates": [], "limitations": []}
        connection = Mock()
        connection.__enter__ = Mock(return_value=connection)
        connection.__exit__ = Mock(return_value=False)
        cursor = Mock()
        cursor.__enter__ = Mock(return_value=cursor)
        cursor.__exit__ = Mock(return_value=False)
        connection.cursor.return_value = cursor
        pool = Mock()
        pool.connection.return_value = connection
        with patch.object(h6_agent, "_require_head_nurse"), \
             patch.object(h6_agent, "get_db_pool", return_value=pool), \
             patch.object(h6_agent, "_recommendations", return_value=ranking) as recommend:
            result = h6_agent.recommendations(_request(), patient_id="P-TEST", specialty="Cardiology")
        self.assertEqual(result, ranking)
        recommend.assert_called_once_with(cursor, "P-TEST", "Cardiology")

    def test_explanation_is_grounded_in_fresh_ranking_without_patient_clinical_context(self):
        ranking = {
            "patient": {"patient_id": "P-TEST", "name": "Synthetic Patient", "primary_condition": "private condition"},
            "requested_specialty": "Cardiology",
            "ranked_candidates": [
                {"nurse_id": "N-1", "nurse_name": "Nurse One", "score": 55.0,
                 "reasons": ["specialty match"], "current_load": 1, "capacity": 3},
                {"nurse_id": "N-2", "nurse_name": "Nurse Two", "score": 40.0,
                 "reasons": ["available capacity"], "current_load": 2, "capacity": 4},
            ],
            "excluded_candidates": [], "patient_context": {"open_device_alarms": 0}, "limitations": ["No distance data."],
        }
        settings = SimpleNamespace(carecompass_enable_gemini=True, gemini_provider_configured=True,
                                   google_genai_use_vertexai=False, gemini_api_key="unit-test-api-key",
                                   carecompass_local_database_only=True, gemini_enabled_for_local=True,
                                   google_cloud_project="", google_cloud_location="",
                                   gemini_model="test-model")
        connection = Mock()
        cursor = Mock()
        connection.__enter__ = Mock(return_value=connection)
        connection.__exit__ = Mock(return_value=False)
        cursor.__enter__ = Mock(return_value=cursor)
        cursor.__exit__ = Mock(return_value=False)
        connection.cursor.return_value = cursor
        pool = Mock()
        pool.connection.return_value = connection
        body = h6_agent.H6ExplainBody(patient_id="P-TEST", specialty="Cardiology",
                                     messages=[{"role": "user", "content": "Why is the first nurse suitable?"}])
        api_response = Response()
        with patch.object(h6_agent, "_require_head_nurse"), \
             patch.object(h6_agent, "get_settings", return_value=settings), \
             patch.object(h6_agent, "get_db_pool", return_value=pool), \
             patch.object(h6_agent, "_recommendations", return_value=ranking), \
             patch("app.gemini_provider.generate_with_tools", return_value=("The candidate matches the requested specialty.", [])) as generate:
            result = h6_agent.explain_recommendations(body, _request(), api_response)

        self.assertTrue(result["ranking_refreshed"])
        self.assertEqual(result["answer"], "The candidate matches the requested specialty.")
        self.assertEqual(result["deterministic_evidence"]["ranked_candidates"], [
            {"rank": 1, "nurse_name": "Nurse One", "score": 55.0, "score_display": "55.0", "reasons": ["specialty match"]},
            {"rank": 2, "nurse_name": "Nurse Two", "score": 40.0, "score_display": "40.0", "reasons": ["available capacity"]},
        ])
        self.assertEqual(result["deterministic_evidence"]["total_ranked_candidates"], 2)
        self.assertNotIn("unit-test-api-key", str(result))
        call = generate.call_args.kwargs
        self.assertFalse(call["use_vertexai"])
        self.assertEqual(call["api_key"], "unit-test-api-key")
        self.assertEqual(call["project"], "")
        self.assertEqual(call["tools"], [])
        self.assertIn("Nurse One", call["system_instruction"])
        self.assertNotIn('"score"', call["system_instruction"].split("H6 evidence JSON: ", 1)[1])
        self.assertIn("Nurse Two", call["system_instruction"])
        self.assertNotIn("Synthetic Patient", call["system_instruction"])
        self.assertNotIn("private condition", call["system_instruction"])
        self.assertEqual(result["mode"], "gemini_developer_explanation")
        self.assertIn("h6_evidence;dur=", api_response.headers["Server-Timing"])
        self.assertIn("gemini;dur=", api_response.headers["Server-Timing"])
        self.assertTrue(api_response.headers["X-Request-ID"])
        self.assertEqual(call["diagnostic_request_id"], api_response.headers["X-Request-ID"])
        self.assertEqual(call["request_timeout_ms"], 30_000)
        self.assertEqual(call["max_transient_retries"], 0)
        self.assertEqual(call["max_output_tokens"], 800)
        prompt = call["system_instruction"]
        self.assertIn("compare the first two by name and recorded reasons", prompt)
        self.assertIn("Never generate, estimate, restate, or modify numeric H6 scores", prompt)
        self.assertIn("For general questions, answer naturally", prompt)
        self.assertIn('"ranked_candidates"', prompt)

    def test_single_candidate_evidence_contract_keeps_exact_score_and_no_second_candidate(self):
        evidence = h6_agent._deterministic_explanation_evidence([
            {"nurse_name": "Nurse One", "score": 55.25, "reasons": ["specialty match"]},
        ])
        self.assertEqual(evidence, {
            "ranked_candidates": [{
                "rank": 1, "nurse_name": "Nurse One", "score": 55.25,
                "score_display": "55.25", "reasons": ["specialty match"],
            }],
            "total_ranked_candidates": 1,
        })

    def test_single_candidate_general_question_keeps_answer_conversational(self):
        ranking = {
            "requested_specialty": "Cardiology",
            "ranked_candidates": [{"nurse_name": "Nurse One", "score": 55.25,
                                   "reasons": ["specialty match"]}],
            "excluded_candidates": [], "patient_context": {}, "limitations": [],
        }
        settings = SimpleNamespace(
            carecompass_enable_gemini=True, gemini_provider_configured=True,
            google_genai_use_vertexai=False, gemini_api_key="unit-test-api-key",
            carecompass_local_database_only=True, gemini_enabled_for_local=True,
            google_cloud_project="", google_cloud_location="", gemini_model="test-model",
        )
        connection = Mock(); cursor = Mock()
        connection.__enter__ = Mock(return_value=connection); connection.__exit__ = Mock(return_value=False)
        cursor.__enter__ = Mock(return_value=cursor); cursor.__exit__ = Mock(return_value=False)
        connection.cursor.return_value = cursor
        pool = Mock(); pool.connection.return_value = connection
        body = h6_agent.H6ExplainBody(
            patient_id="P-TEST", specialty="Cardiology",
            messages=[{"role": "user", "content": "In general, what does a specialty match tell me?"}],
        )
        with patch.object(h6_agent, "_require_head_nurse"), \
             patch.object(h6_agent, "get_settings", return_value=settings), \
             patch.object(h6_agent, "get_db_pool", return_value=pool), \
             patch.object(h6_agent, "_recommendations", return_value=ranking), \
             patch("app.gemini_provider.generate_with_tools", return_value=("A specialty match means the nurse's recorded specialty matches the selected care specialty.", [])) as generate:
            result = h6_agent.explain_recommendations(body, _request(), Response())

        self.assertEqual(result["answer"], "A specialty match means the nurse's recorded specialty matches the selected care specialty.")
        self.assertEqual(result["deterministic_evidence"]["ranked_candidates"][0]["score_display"], "55.25")
        self.assertEqual(result["deterministic_evidence"]["total_ranked_candidates"], 1)
        self.assertIn("For general questions, answer naturally", generate.call_args.kwargs["system_instruction"])
        evidence_json = generate.call_args.kwargs["system_instruction"].split("H6 evidence JSON: ", 1)[1]
        self.assertNotIn('"score"', evidence_json)

    def test_h6_missing_evidence_and_provider_failure_stay_safe(self):
        settings = SimpleNamespace(carecompass_enable_gemini=True, gemini_provider_configured=True,
                                   google_genai_use_vertexai=False, gemini_api_key="unit-test-api-key",
                                   carecompass_local_database_only=True, gemini_enabled_for_local=True,
                                   google_cloud_project="", google_cloud_location="", gemini_model="test-model")
        ranking = {"ranked_candidates": [], "excluded_candidates": [], "patient_context": {},
                   "requested_specialty": "test specialty", "limitations": ["distance not recorded"]}
        connection = Mock(); cursor = Mock()
        connection.__enter__ = Mock(return_value=connection); connection.__exit__ = Mock(return_value=False)
        cursor.__enter__ = Mock(return_value=cursor); cursor.__exit__ = Mock(return_value=False)
        connection.cursor.return_value = cursor
        pool = Mock(); pool.connection.return_value = connection
        body = h6_agent.H6ExplainBody(patient_id="P-TEST", specialty="test specialty",
                                     messages=[{"role": "user", "content": "Is anyone eligible?"}])
        with patch.object(h6_agent, "_require_head_nurse"), \
             patch.object(h6_agent, "get_settings", return_value=settings), \
             patch.object(h6_agent, "get_db_pool", return_value=pool), \
             patch.object(h6_agent, "_recommendations", return_value=ranking), \
             patch("app.gemini_provider.generate_with_tools", return_value=("No eligible recommendation is present.", [])) as generate:
            result = h6_agent.explain_recommendations(body, _request(), Response())
        self.assertEqual(result["answer"], "No eligible recommendation is present.")
        self.assertIn("If no ranked candidates exist, say no eligible recommendation is present", generate.call_args.kwargs["system_instruction"])

        from app.gemini_provider import GeminiTimedOut
        with patch.object(h6_agent, "_require_head_nurse"), \
             patch.object(h6_agent, "get_settings", return_value=settings), \
             patch.object(h6_agent, "get_db_pool", return_value=pool), \
             patch.object(h6_agent, "_recommendations", return_value=ranking), \
             patch("app.gemini_provider.generate_with_tools", side_effect=GeminiTimedOut(
                 "Gemini did not finish before its request deadline. Please try again shortly.")):
            with self.assertRaises(HTTPException) as failure:
                h6_agent.explain_recommendations(body, _request(), Response())
        self.assertEqual(failure.exception.status_code, 504)
        self.assertEqual(failure.exception.detail["error"], "Gemini did not finish before its request deadline. Please try again shortly.")

        from app.gemini_provider import GeminiRateLimited
        rate_response = Response()
        with patch.object(h6_agent, "_require_head_nurse"), \
             patch.object(h6_agent, "get_settings", return_value=settings), \
             patch.object(h6_agent, "get_db_pool", return_value=pool), \
             patch.object(h6_agent, "_recommendations", return_value=ranking), \
             patch("app.gemini_provider.generate_with_tools", side_effect=GeminiRateLimited(
                 "Gemini is rate-limited or its current quota is exhausted. Wait before trying again.",
                 retry_after_seconds=1.5,
             )):
            with self.assertRaises(HTTPException) as limited:
                h6_agent.explain_recommendations(body, _request(), rate_response)
        self.assertEqual(limited.exception.status_code, 429)
        self.assertIn("current quota", limited.exception.detail["error"])
        self.assertEqual(rate_response.headers["Retry-After"], "2")
        self.assertIn("gemini;dur=", rate_response.headers["Server-Timing"])

    def test_h6_explanation_requires_selected_provider_readiness(self):
        settings = SimpleNamespace(
            carecompass_enable_gemini=True, gemini_provider_configured=False,
            google_genai_use_vertexai=False, gemini_api_key="", gemini_model="test-model",
            carecompass_local_database_only=True, gemini_enabled_for_local=False,
        )
        body = h6_agent.H6ExplainBody(patient_id="P-TEST", specialty="Cardiology",
                                     messages=[{"role": "user", "content": "Explain the ranking."}])
        with patch.object(h6_agent, "_require_head_nurse"), \
             patch.object(h6_agent, "get_settings", return_value=settings), \
             patch.object(h6_agent, "get_db_pool", side_effect=AssertionError("DB should not be queried")):
            with self.assertRaises(HTTPException) as unavailable:
                h6_agent.explain_recommendations(body, _request(), Response())
        self.assertEqual(unavailable.exception.status_code, 503)
        self.assertNotIn("API key", str(unavailable.exception.detail))

    def test_copilot_h6_tool_is_head_nurse_only_and_has_no_write_tools(self):
        tools = sarah_copilot._available_tools({"role": "Head Nurse", "employeeId": "NUR0001"})
        vertex_tools = sarah_copilot._available_tools({"role": "Head Nurse", "employeeId": "NUR0001"}, include_agent_workspaces=False)
        names = {item["function"]["name"] for item in tools}
        vertex_names = {item["function"]["name"] for item in vertex_tools}
        self.assertIn("get_h6_nurse_recommendations", names)
        self.assertNotIn("invoke_existing_sarah_agent", vertex_names)
        self.assertIn("get_h6_nurse_recommendations", vertex_names)
        self.assertFalse(any("approve" in name or "reject" in name or "assign" in name for name in names))
        with self.assertRaises(HTTPException) as denied:
            sarah_copilot._call_tool("get_h6_nurse_recommendations",
                                     {"patient_id": "P-TEST", "specialty": "Cardiology"},
                                     {"role": "Nurse", "nurseId": "N-1"}, _request(),
                                     ["Cardiology"])
        self.assertEqual(denied.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
