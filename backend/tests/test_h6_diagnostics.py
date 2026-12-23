import logging
import unittest

from app.diagnostics import log_stage, safe_error_fields


class H6DiagnosticsTests(unittest.TestCase):
    def test_unauthenticated_h6_rejection_is_correlated_before_authentication(self):
        from fastapi.testclient import TestClient
        from app.main import app

        marker = "diagnostic-probe-body-marker"
        client = TestClient(app, raise_server_exceptions=False)
        try:
            with self.assertLogs(logging.getLogger("care_compass.h6.diagnostics"), level="INFO") as captured:
                response = client.post(
                    "/api/h6/explain",
                    json={
                        "patient_id": "synthetic-diagnostic-probe",
                        "specialty": "synthetic-diagnostic-probe",
                        "messages": [{"role": "user", "content": marker}],
                    },
                )
        finally:
            client.close()

        request_id = response.headers.get("X-Request-ID", "")
        self.assertEqual(response.status_code, 401)
        self.assertRegex(request_id, r"^[0-9a-f]{32}$")
        output = "\n".join(captured.output)
        self.assertIn(f"request_id={request_id} stage=request_entry event=start", output)
        self.assertIn(f"request_id={request_id} stage=handler_dispatch event=start", output)
        self.assertIn(
            f"request_id={request_id} stage=authentication_rejection event=end",
            output,
        )
        self.assertIn("http_status=401", output)
        self.assertIn("error_category=authorization", output)
        self.assertNotIn(marker, output)
        self.assertNotIn("synthetic-diagnostic-probe", output)

    def test_stage_log_contains_only_allowlisted_metadata(self):
        logger = logging.getLogger("care_compass.h6.diagnostics")
        with self.assertLogs(logger, level="INFO") as captured:
            log_stage(logger, "test-correlation-id", "outbound_gemini_request", "start")
            log_stage(logger, "test-correlation-id", "outbound_gemini_request", "end",
                      started_at=0.0, http_status=429,
                      error_category="rate_limit", error_code="http_429")

        output = "\n".join(captured.output)
        self.assertIn("request_id=test-correlation-id", output)
        self.assertIn("stage=outbound_gemini_request", output)
        self.assertIn("timestamp_utc=", output)
        self.assertIn("duration_ms=", output)
        self.assertIn("http_status=429", output)
        self.assertIn("error_category=rate_limit", output)
        self.assertIn("error_code=http_429", output)

    def test_provider_error_mapping_ignores_exception_text(self):
        class ProviderError(Exception):
            status_code = 429
            status = "RESOURCE_EXHAUSTED"

        secret_marker = "never-log-this-value"
        error = ProviderError(secret_marker)
        status, category, code = safe_error_fields(error)
        self.assertEqual((status, category, code), (429, "rate_limit", "http_429"))
        self.assertNotIn(secret_marker, f"{status} {category} {code}")


if __name__ == "__main__":
    unittest.main()
