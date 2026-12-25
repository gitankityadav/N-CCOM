from types import SimpleNamespace
import os
from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

LOCAL_DATABASE_URL = "postgresql://local:local@127.0.0.1:55432/care_compass_local"
os.environ.update({
    "DATABASE_URL": LOCAL_DATABASE_URL,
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
    "VITE_API_URL": "http://127.0.0.1:8000",
    "CORS_ORIGINS": "http://127.0.0.1:5173",
    "CARECOMPASS_SESSION_SECRET": "unit-test-session-secret",
    "CARECOMPASS_LOCAL_DATABASE_ONLY": "true",
    "CARECOMPASS_ENABLE_GEMINI": "false",
    "GOOGLE_GENAI_USE_VERTEXAI": "false",
    "GEMINI_API_KEY": "",
    "NODE_ENV": "development",
})

from app import gemini_provider
from app.config import Settings
from app.copilot_context import model_context_for_tool


class FakePart:
    @staticmethod
    def from_text(*, text):
        return {"text": text}

    @staticmethod
    def from_function_response(*, name, response):
        return {"function_response": {"name": name, **response}}


class FakeTypes:
    Part = FakePart
    FunctionDeclaration = staticmethod(lambda **kwargs: kwargs)
    Tool = staticmethod(lambda **kwargs: kwargs)
    HttpOptions = staticmethod(lambda **kwargs: kwargs)
    HttpRetryOptions = staticmethod(lambda **kwargs: kwargs)
    AutomaticFunctionCallingConfig = staticmethod(lambda **kwargs: kwargs)
    GenerateContentConfig = staticmethod(lambda **kwargs: kwargs)
    Content = staticmethod(lambda **kwargs: kwargs)


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.closed = False
        self.models = self

    def generate_content(self, **kwargs):
        self.calls.append(deepcopy(kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def close(self):
        self.closed = True


def _response(text=None, function_calls=None):
    calls = function_calls or []
    content = {"role": "model", "parts": [{"function_call": call} for call in calls]}
    return SimpleNamespace(
        text=text,
        function_calls=calls,
        candidates=[SimpleNamespace(content=content)],
    )


def _tool_spec():
    return [{"type": "function", "function": {
        "name": "search_care_compass_data",
        "description": "Search authorized records.",
        "parameters": {"type": "object", "properties": {"dataset": {"type": "string"}},
                       "required": ["dataset"], "additionalProperties": False},
    }}]


def _install_fake_client(monkeypatch, client):
    fake_genai = SimpleNamespace(Client=lambda **kwargs: client)
    monkeypatch.setattr(gemini_provider, "_load_sdk", lambda: (fake_genai, FakeTypes))


class GeminiIntegrationTests(unittest.TestCase):
    def install_fake_client(self, client):
        self.client_init = {}
        def create_client(**kwargs):
            self.client_init.update(kwargs)
            return client
        fake_genai = SimpleNamespace(Client=create_client)
        self.sdk_patch = patch.object(gemini_provider, "_load_sdk", return_value=(fake_genai, FakeTypes))
        self.sdk_patch.start()
        self.addCleanup(self.sdk_patch.stop)

    def test_local_gemini_gate_is_disabled_by_default(self):
        settings = Settings(database_url=LOCAL_DATABASE_URL)
        self.assertFalse(settings.gemini_enabled_for_local)

    def test_local_credential_file_unavailable_is_reported_without_reading_or_network(self):
        script = Path(__file__).resolve().parents[2] / "scripts" / "check_vertex_readiness.py"
        spec = importlib.util.spec_from_file_location("vertex_readiness", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with patch.dict(os.environ, {"GOOGLE_APPLICATION_CREDENTIALS": "unavailable-test-path"}), \
             patch.object(Path, "is_file", return_value=False):
            status, _ = module._check_adc()
        self.assertEqual(status, "MISSING")

    def test_local_gemini_gate_requires_selected_provider_and_exact_local_nonproduction(self):
        with patch.dict(os.environ, {"NODE_ENV": "development"}):
            settings = Settings(
                database_url=LOCAL_DATABASE_URL,
                carecompass_enable_gemini=True,
                google_genai_use_vertexai=True, google_cloud_project="unit-test-project", google_cloud_location="unit-test-location",
                gemini_model="unit-test-model",
            )
            self.assertTrue(settings.gemini_enabled_for_local)
            self.assertTrue(Settings(
                database_url=LOCAL_DATABASE_URL,
                carecompass_enable_gemini=True,
                google_genai_use_vertexai=False, google_cloud_project="unit-test-project", google_cloud_location="unit-test-location",
                gemini_model="unit-test-model", gemini_api_key="unit-test-api-key",
            ).gemini_enabled_for_local)
            self.assertFalse(Settings(
                database_url=LOCAL_DATABASE_URL,
                carecompass_enable_gemini=True,
                google_genai_use_vertexai=False, gemini_model="unit-test-model",
            ).gemini_enabled_for_local)
            remote_settings = Settings(
                database_url="postgresql://remote:remote@db.example.com:5432/care_compass",
                db_host="db.example.com",
                db_port=5432,
                db_name="care_compass",
                db_user="remote",
                db_password="remote",
                carecompass_enable_gemini=True,
                google_genai_use_vertexai=True, google_cloud_project="unit-test-project", google_cloud_location="unit-test-location",
                gemini_model="unit-test-model",
            )
            self.assertFalse(remote_settings.gemini_enabled_for_local)
        with patch.dict(os.environ, {"NODE_ENV": "production"}):
            production_settings = Settings(
                database_url=LOCAL_DATABASE_URL,
                carecompass_enable_gemini=True,
                google_genai_use_vertexai=True, google_cloud_project="unit-test-project", google_cloud_location="unit-test-location",
                gemini_model="unit-test-model",
            )
            self.assertFalse(production_settings.gemini_enabled_for_local)

    def test_text_response_uses_configured_model_and_closes_client(self):
        client = FakeClient([_response(text="Hello, I can help.")])
        self.install_fake_client(client)

        def unexpected_tool(*_):
            self.fail("No tool was expected")

        answer, invoked = gemini_provider.generate_with_tools(
            project="unit-test-project", location="unit-test-location", model="gemini-test-model",
            system_instruction="Use verified data.",
            messages=[{"role": "user", "content": "Hello"}],
            tools=_tool_spec(), tool_executor=unexpected_tool,
        )

        self.assertEqual(answer, "Hello, I can help.")
        self.assertEqual(invoked, [])
        self.assertEqual(client.calls[0]["model"], "gemini-test-model")
        self.assertEqual(self.client_init["enterprise"], True)
        self.assertEqual(self.client_init["project"], "unit-test-project")
        self.assertEqual(self.client_init["location"], "unit-test-location")
        self.assertEqual(client.calls[0]["config"]["system_instruction"], "Use verified data.")
        self.assertTrue(client.calls[0]["config"]["automatic_function_calling"]["disable"])
        self.assertTrue(client.closed)

    def test_missing_vertex_project_or_location_fails_before_sdk_initialization(self):
        with self.assertRaisesRegex(gemini_provider.GeminiProviderError, "project and location"):
            gemini_provider.generate_with_tools(
                project="", location="", model="gemini-test-model", system_instruction="system",
                messages=[{"role": "user", "content": "hello"}], tools=[],
                tool_executor=lambda *_: self.fail("No tool should run"),
            )

    def test_developer_api_client_uses_explicit_server_key_and_bounded_transport(self):
        client = FakeClient([])
        self.install_fake_client(client)
        gemini_provider.initialize_gemini_client(
            use_vertexai=False, api_key="unit-test-api-key", project="", location="",
            model="gemini-test-model",
        )
        self.assertEqual(self.client_init["api_key"], "unit-test-api-key")
        self.assertNotIn("project", self.client_init)
        self.assertNotIn("location", self.client_init)
        self.assertEqual(self.client_init["http_options"]["timeout"], gemini_provider.REQUEST_TIMEOUT_MS)

    def test_provider_selection_uses_vertex_identity_without_api_key(self):
        client = FakeClient([])
        self.install_fake_client(client)
        gemini_provider.initialize_gemini_client(
            use_vertexai=True, api_key="must-not-be-used", project="test-project",
            location="test-location", model="gemini-test-model",
        )
        self.assertEqual(self.client_init["enterprise"], True)
        self.assertNotIn("api_key", self.client_init)

    def test_vertex_express_mode_uses_api_key_when_no_project_is_set(self):
        client = FakeClient([])
        self.install_fake_client(client)
        gemini_provider.initialize_gemini_client(
            use_vertexai=True, api_key="unit-test-api-key", project="", location="",
            model="gemini-test-model",
        )
        self.assertEqual(self.client_init["vertexai"], True)
        self.assertEqual(self.client_init["api_key"], "unit-test-api-key")
        self.assertNotIn("project", self.client_init)

    def test_vertex_settings_report_express_and_adc_modes(self):
        from app.config import Settings
        express = Settings(google_genai_use_vertexai=True, gemini_api_key="k", gemini_model="m",
                           google_cloud_project="", google_cloud_location="")
        adc = Settings(google_genai_use_vertexai=True, gemini_api_key="", gemini_model="m",
                       google_cloud_project="p", google_cloud_location="us-central1")
        neither = Settings(google_genai_use_vertexai=True, gemini_api_key="", gemini_model="m",
                           google_cloud_project="", google_cloud_location="")
        self.assertEqual((express.vertex_mode, express.gemini_provider_configured), ("express", True))
        self.assertEqual((adc.vertex_mode, adc.gemini_provider_configured), ("adc", True))
        self.assertEqual((neither.vertex_mode, neither.gemini_provider_configured), ("none", False))

    def test_separate_vertex_key_is_used_for_vertex_and_developer_key_is_kept(self):
        from app.config import Settings
        both = dict(gemini_api_key="developer-key", vertex_api_key="vertex-key", gemini_model="m",
                    google_cloud_project="", google_cloud_location="")
        self.assertEqual(gemini_provider.provider_api_key(Settings(google_genai_use_vertexai=True, **both)), "vertex-key")
        self.assertEqual(gemini_provider.provider_api_key(Settings(google_genai_use_vertexai=False, **both)), "developer-key")
        fallback = Settings(google_genai_use_vertexai=True, gemini_api_key="developer-key", vertex_api_key="",
                            gemini_model="m", google_cloud_project="", google_cloud_location="")
        self.assertEqual(gemini_provider.provider_api_key(fallback), "developer-key")

    def test_missing_developer_api_key_and_model_fail_before_sdk_initialization(self):
        self.install_fake_client(FakeClient([]))
        with self.assertRaisesRegex(gemini_provider.GeminiConfigurationError, "API key"):
            gemini_provider.initialize_gemini_client(
                use_vertexai=False, api_key=" ", project="", location="", model="gemini-test-model",
            )
        with self.assertRaisesRegex(gemini_provider.GeminiConfigurationError, "model"):
            gemini_provider.initialize_gemini_client(
                use_vertexai=False, api_key="unit-test-api-key", project="", location="", model=" ",
            )
        self.assertEqual(self.client_init, {})

    def test_settings_select_exactly_one_configured_provider(self):
        developer = Settings(
            database_url=LOCAL_DATABASE_URL, carecompass_enable_gemini=True,
            google_genai_use_vertexai=False, gemini_api_key="unit-test-api-key",
            gemini_model="unit-test-model",
        )
        self.assertTrue(developer.gemini_provider_configured)
        self.assertTrue(developer.gemini_enabled_for_local)
        # Vertex with neither project/location nor an express-mode key is not configured.
        vertex_missing = Settings(
            database_url=LOCAL_DATABASE_URL, carecompass_enable_gemini=True,
            google_genai_use_vertexai=True, gemini_api_key="",
            gemini_model="unit-test-model",
        )
        self.assertFalse(vertex_missing.gemini_provider_configured)
        self.assertFalse(vertex_missing.gemini_enabled_for_local)
        missing_key = Settings(
            database_url=LOCAL_DATABASE_URL, carecompass_enable_gemini=True,
            google_genai_use_vertexai=False, gemini_model="unit-test-model",
        )
        self.assertFalse(missing_key.gemini_provider_configured)
        disabled = Settings(
            database_url=LOCAL_DATABASE_URL, carecompass_enable_gemini=False,
            google_genai_use_vertexai=False, gemini_api_key="unit-test-api-key",
            gemini_model="unit-test-model",
        )
        self.assertTrue(disabled.gemini_provider_configured)
        self.assertFalse(disabled.gemini_enabled_for_local)

    def test_missing_model_fails_before_sdk_initialization(self):
        with self.assertRaisesRegex(gemini_provider.GeminiConfigurationError, "model"):
            gemini_provider.initialize_vertex_client(project="approved-by-test", location="approved-by-test", model=" ")

    def test_conversation_history_keeps_prior_turns_for_followups(self):
        client = FakeClient([_response(text="Candidate two has more remaining capacity.")])
        self.install_fake_client(client)
        history = [
            {"role": "user", "content": "Rank nurses for P-TEST in Cardiology."},
            {"role": "assistant", "content": "Candidate one ranked first; candidate two ranked second."},
            {"role": "user", "content": "Compare the second nurse with the first."},
        ]
        gemini_provider.generate_with_tools(
            project="unit-test-project", location="unit-test-location", model="gemini-test-model",
            system_instruction="Use retrieved H6 evidence.", messages=history, tools=[],
            tool_executor=lambda *_: self.fail("No tool was expected"),
        )
        self.assertEqual([item["role"] for item in client.calls[0]["contents"]], ["user", "model", "user"])
        self.assertIn("second nurse", client.calls[0]["contents"][-1]["parts"][0]["text"])

    def test_installed_google_sdk_accepts_tool_schema_and_turns(self):
        _, types = gemini_provider._load_sdk()
        tool_declarations = gemini_provider._tool_declarations(types, _tool_spec())
        config = types.GenerateContentConfig(
            system_instruction="Use verified data.",
            tools=tool_declarations,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
            max_output_tokens=1200,
        )
        history = gemini_provider._history_content(types, [
            {"role": "assistant", "content": "Welcome."},
            {"role": "user", "content": "Any open alerts?"},
        ])
        function_response = types.Content(
            role="user",
            parts=[types.Part.from_function_response(
                name="search_care_compass_data",
                response={"result": {"count": 2}},
            )],
        )

        self.assertEqual(len(config.tools[0].function_declarations), 1)
        self.assertEqual(history[0].role, "user")
        self.assertEqual(function_response.role, "user")  # Gemini rejects any role other than user or model

    def test_function_call_runs_only_backend_tool_then_returns_final_text(self):
        call = SimpleNamespace(name="search_care_compass_data", args={"dataset": "patient_alerts"})
        client = FakeClient([
            _response(function_calls=[call]),
            _response(text="There are two verified open alerts."),
        ])
        self.install_fake_client(client)
        executed = []

        def executor(name, args):
            executed.append((name, args))
            return {"dataset": args["dataset"], "count": 2}, "Care Compass records: open patient risks"

        answer, invoked = gemini_provider.generate_with_tools(
            project="unit-test-project", location="unit-test-location", model="gemini-test-model",
            system_instruction="Use tools for current data.",
            messages=[{"role": "user", "content": "Any open alerts?"}],
            tools=_tool_spec(), tool_executor=executor,
        )

        self.assertEqual(answer, "There are two verified open alerts.")
        self.assertEqual(executed, [("search_care_compass_data", {"dataset": "patient_alerts"})])
        self.assertEqual(invoked, ["Care Compass records: open patient risks"])
        self.assertEqual(client.calls[1]["contents"][-1]["parts"][0]["function_response"]["result"]["count"], 2)
        self.assertEqual(client.calls[1]["contents"][-1]["role"], "user")  # "tool" is rejected by Gemini with 400 INVALID_ARGUMENT
        self.assertTrue(client.closed)

    def test_sequential_tool_calls_feed_each_verified_result_back_to_model(self):
        first = SimpleNamespace(name="search_care_compass_data", args={"dataset": "patient_alerts"})
        second = SimpleNamespace(name="search_care_compass_data", args={"dataset": "device_alarms"})
        client = FakeClient([
            _response(function_calls=[first]),
            _response(function_calls=[second]),
            _response(text="I checked both current datasets."),
        ])
        self.install_fake_client(client)
        executed = []

        def executor(name, args):
            result = {"dataset": args["dataset"], "records": [{"status": "open"}]}
            executed.append((name, args["dataset"]))
            return result, args["dataset"]

        answer, invoked = gemini_provider.generate_with_tools(
            project="unit-test-project", location="unit-test-location", model="gemini-test-model",
            system_instruction="Use current evidence.", messages=[{"role": "user", "content": "Summarise open alarms."}],
            tools=_tool_spec(), tool_executor=executor,
        )
        self.assertEqual(answer, "I checked both current datasets.")
        self.assertEqual(executed, [("search_care_compass_data", "patient_alerts"),
                                    ("search_care_compass_data", "device_alarms")])
        self.assertIn("patient_alerts", str(client.calls[1]["contents"][-1]))
        self.assertIn("device_alarms", str(client.calls[2]["contents"][-1]))
        self.assertEqual(invoked, ["patient_alerts", "device_alarms"])

    def test_unknown_and_repeated_tool_calls_never_repeat_backend_query(self):
        unknown = SimpleNamespace(name="execute_unrestricted_sql", args={"query": "SELECT 1"})
        registered = SimpleNamespace(name="search_care_compass_data", args={"dataset": "patient_alerts"})
        client = FakeClient([
            _response(function_calls=[unknown]),
            _response(function_calls=[registered]),
            _response(function_calls=[registered]),
            _response(text="I used the available record result once."),
        ])
        self.install_fake_client(client)
        executed = []

        def executor(name, args):
            executed.append((name, args))
            return {"records": []}, "patient alerts"

        answer, _ = gemini_provider.generate_with_tools(
            project="unit-test-project", location="unit-test-location", model="gemini-test-model",
            system_instruction="Use only registered tools.", messages=[{"role": "user", "content": "Find alerts."}],
            tools=_tool_spec(), tool_executor=executor,
        )
        self.assertEqual(answer, "I used the available record result once.")
        self.assertEqual(len(executed), 1)
        first_tool_result = client.calls[1]["contents"][-1]["parts"][0]["function_response"]["result"]
        duplicate_result = client.calls[3]["contents"][-1]["parts"][0]["function_response"]["result"]
        self.assertIn("not registered", first_tool_result["error"])
        self.assertIn("duplicate", duplicate_result["error"])

    def test_tool_timeout_is_returned_as_safe_evidence_for_a_final_answer(self):
        call = SimpleNamespace(name="search_care_compass_data", args={"dataset": "patient_alerts"})
        client = FakeClient([
            _response(function_calls=[call]),
            _response(text="The live alert query timed out, so I cannot report its results."),
        ])
        self.install_fake_client(client)
        answer, _ = gemini_provider.generate_with_tools(
            project="unit-test-project", location="unit-test-location", model="gemini-test-model",
            system_instruction="Do not invent missing data.", messages=[{"role": "user", "content": "Any open alerts?"}],
            tools=_tool_spec(), tool_executor=lambda *_: (_ for _ in ()).throw(TimeoutError("private detail")),
        )
        self.assertIn("cannot report", answer)
        tool_result = client.calls[1]["contents"][-1]["parts"][0]["function_response"]["result"]
        self.assertIn("authorized tool failed", tool_result["error"])
        self.assertNotIn("private detail", str(tool_result))

    def test_timeout_and_rate_limit_are_safely_classified(self):
        timeout_client = FakeClient([TimeoutError("private request detail")])
        self.install_fake_client(timeout_client)
        with self.assertRaises(gemini_provider.GeminiTimedOut) as timeout_error:
            gemini_provider.generate_with_tools(
                project="unit-test-project", location="unit-test-location", model="gemini-test-model",
                system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                tools=[], tool_executor=lambda *_: self.fail("No tool was expected"),
            )
        self.assertNotIn("private request detail", str(timeout_error.exception))
        self.assertTrue(timeout_client.closed)

        rate_error = RuntimeError("private rate limit detail")
        rate_error.code = 429
        rate_error.status = "RESOURCE_EXHAUSTED"
        rate_client = FakeClient([rate_error, rate_error, rate_error])
        self.install_fake_client(rate_client)
        with patch.object(gemini_provider.time, "sleep") as sleep:
            with self.assertRaises(gemini_provider.GeminiRateLimited) as rate_exception:
                gemini_provider.generate_with_tools(
                    project="unit-test-project", location="unit-test-location", model="gemini-test-model",
                    system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                    tools=[], tool_executor=lambda *_: self.fail("No tool was expected"),
                )
        self.assertNotIn("private rate limit detail", str(rate_exception.exception))
        self.assertTrue(rate_client.closed)
        self.assertEqual(len(rate_client.calls), 1)
        sleep.assert_not_called()

        retry_error = RuntimeError("private rate limit detail")
        retry_error.code = 429
        retry_error.status = "RESOURCE_EXHAUSTED"
        retry_error.response = SimpleNamespace(headers={"Retry-After": "1"})
        retry_client = FakeClient([retry_error, _response(text="recovered")])
        self.install_fake_client(retry_client)
        with patch.object(gemini_provider.time, "sleep") as sleep:
            answer, _ = gemini_provider.generate_with_tools(
                project="unit-test-project", location="unit-test-location", model="gemini-test-model",
                system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                tools=[], tool_executor=lambda *_: self.fail("No tool was expected"),
                max_transient_retries=1,
            )
        self.assertEqual(answer, "recovered")
        self.assertEqual(len(retry_client.calls), 2)
        sleep.assert_called_once_with(1.0)

        long_wait_error = RuntimeError("private rate limit detail")
        long_wait_error.code = 429
        long_wait_error.status = "RESOURCE_EXHAUSTED"
        long_wait_error.response = SimpleNamespace(headers={"Retry-After": "30"})
        long_wait_client = FakeClient([long_wait_error, _response(text="must not retry")])
        self.install_fake_client(long_wait_client)
        with self.assertRaises(gemini_provider.GeminiRateLimited):
            gemini_provider.generate_with_tools(
                project="unit-test-project", location="unit-test-location", model="gemini-test-model",
                system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                tools=[], tool_executor=lambda *_: self.fail("No tool was expected"),
                max_transient_retries=1,
            )
        self.assertEqual(len(long_wait_client.calls), 1)

        deadline_error = RuntimeError("private deadline detail")
        deadline_error.code = 504
        deadline_error.status = "DEADLINE_EXCEEDED"
        deadline_client = FakeClient([deadline_error, deadline_error, deadline_error])
        self.install_fake_client(deadline_client)
        with self.assertRaises(gemini_provider.GeminiTimedOut) as deadline:
            gemini_provider.generate_with_tools(
                project="unit-test-project", location="unit-test-location", model="gemini-test-model",
                system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                tools=[], tool_executor=lambda *_: self.fail("No tool was expected"),
            )
        self.assertNotIn("private deadline detail", str(deadline.exception))
        self.assertEqual(gemini_provider._safe_provider_status(deadline_error), "DEADLINE_EXCEEDED")

    def test_provider_auth_and_configuration_errors_are_actionable_and_redacted(self):
        denied = RuntimeError("private identity detail")
        denied.code = 403
        client = FakeClient([denied])
        self.install_fake_client(client)
        with self.assertRaises(gemini_provider.GeminiAuthorizationError) as auth_error:
            gemini_provider.generate_with_tools(
                project="unit-test-project", location="unit-test-location", model="gemini-test-model",
                system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                tools=[], tool_executor=lambda *_: self.fail("No tool should run"),
            )
        self.assertNotIn("private identity detail", str(auth_error.exception))
        self.assertIn("identity", str(auth_error.exception))

        api_denied = RuntimeError("private API key detail")
        api_denied.code = 403
        api_client = FakeClient([api_denied])
        self.install_fake_client(api_client)
        with self.assertRaises(gemini_provider.GeminiAuthorizationError) as api_error:
            gemini_provider.generate_with_tools(
                use_vertexai=False, api_key="unit-test-api-key", model="gemini-test-model",
                system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                tools=[], tool_executor=lambda *_: self.fail("No tool should run"),
            )
        self.assertNotIn("unit-test-api-key", str(api_error.exception))
        self.assertNotIn("private API key detail", str(api_error.exception))
        self.assertIn("Developer API", str(api_error.exception))

        bad_model = RuntimeError("private model response detail")
        bad_model.code = 400
        bad_client = FakeClient([bad_model])
        self.install_fake_client(bad_client)
        with self.assertRaises(gemini_provider.GeminiConfigurationError) as config_error:
            gemini_provider.generate_with_tools(
                project="unit-test-project", location="unit-test-location", model="gemini-test-model",
                system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                tools=[], tool_executor=lambda *_: self.fail("No tool should run"),
            )
        self.assertNotIn("private model response detail", str(config_error.exception))

    def test_transient_503_retries_twice_then_succeeds_without_replaying_tools(self):
        error_one = RuntimeError("temporary provider failure")
        error_one.code = 503
        error_two = RuntimeError("temporary provider failure")
        error_two.code = 503
        client = FakeClient([error_one, error_two, _response(text="Recovered")])
        self.install_fake_client(client)
        tool_calls = []
        with patch.object(gemini_provider.time, "sleep") as sleep:
            answer, invoked = gemini_provider.generate_with_tools(
                project="unit-test-project", location="unit-test-location", model="gemini-test-model",
                system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                tools=[], tool_executor=lambda *args: tool_calls.append(args),
            )
        self.assertEqual(answer, "Recovered")
        self.assertEqual(len(client.calls), 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.5, 1.0])
        self.assertEqual(tool_calls, [])

    def test_permanent_400_is_not_retried(self):
        error = RuntimeError("invalid request")
        error.code = 400
        client = FakeClient([error, _response(text="must not be reached")])
        self.install_fake_client(client)
        with patch.object(gemini_provider.time, "sleep") as sleep:
            with self.assertRaises(gemini_provider.GeminiProviderError):
                gemini_provider.generate_with_tools(
                    project="unit-test-project", location="unit-test-location", model="gemini-test-model",
                    system_instruction="system", messages=[{"role": "user", "content": "hello"}],
                    tools=[], tool_executor=lambda *_: self.fail("No tool was expected"),
                )
        self.assertEqual(len(client.calls), 1)
        sleep.assert_not_called()

    def test_provider_context_omits_direct_identifiers_and_bounds_rows(self):
        result = model_context_for_tool("search_care_compass_data", {"dataset": "patients"},
            {"role": "Head Nurse"}, {"returned": 15, "records": [
                {"patient_id": f"test-{i}", "first_name": "Test", "primary_condition": "Test",
                 "phone": "withheld", "unknown_internal": "withheld"} for i in range(15)
            ]})
        self.assertEqual(len(result["records"]), 12)
        self.assertEqual(result["omitted_count"], 3)
        self.assertTrue(all("phone" not in row and "unknown_internal" not in row for row in result["records"]))
        self.assertTrue(all(set(row) <= {"patient_id", "first_name", "primary_condition"} for row in result["records"]))


if __name__ == "__main__":
    unittest.main()

