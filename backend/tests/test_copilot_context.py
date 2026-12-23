import unittest

from app.copilot_context import model_context_for_tool


class CopilotContextAllowlistTests(unittest.TestCase):
    def test_dataset_unknown_columns_are_excluded_and_role_fields_are_separate(self):
        row = {"patient_id": "fixture", "risk_score": 3, "primary_condition": "fixture",
               "address": "sensitive", "email": "sensitive", "secret_column": "sensitive"}
        nurse = model_context_for_tool("search_care_compass_data", {"dataset": "my_care"},
            {"role": "Nurse"}, {"returned": 1, "records": [row]})
        self.assertEqual(set(nurse["records"][0]), {"patient_id", "risk_score"})
        head = model_context_for_tool("search_care_compass_data", {"dataset": "patients"},
            {"role": "Head Nurse"}, {"returned": 1, "records": [row]})
        self.assertNotIn("address", head["records"][0])
        self.assertNotIn("email", head["records"][0])
        self.assertNotIn("secret_column", head["records"][0])
        self.assertEqual(model_context_for_tool("search_care_compass_data", {"dataset": "nursing_workforce"},
            {"role": "Nurse"}, {"returned": 1, "records": [row]})["records"], [])

    def test_h6_and_sarah_workspace_projection_omits_unlisted_fields(self):
        h6 = model_context_for_tool("get_h6_nurse_recommendations", {}, {"role": "Head Nurse"}, {
            "patient": {"patient_id": "fixture", "name": "omit"}, "agent": "H6 Nurse Assignment Agent",
            "mode": "read_only_recommendation", "requested_specialty": "fixture",
            "ranked_candidates": [{"nurse_id": "fixture", "score": 10, "reasons": [], "secret": "omit"}],
            "excluded_candidates": [{"nurse_id": "fixture", "reason": "capacity", "secret": "omit"}],
            "patient_context": {"open_device_alarms": 1, "secret": "omit"},
            "limitations": [], "unexpected": "omit",
        })
        self.assertNotIn("patient", h6)
        self.assertNotIn("unexpected", h6)
        self.assertNotIn("secret", h6["ranked_candidates"][0])
        self.assertEqual(h6["excluded_candidates"][0]["reason"], "capacity")
        workspace = model_context_for_tool("invoke_existing_sarah_agent", {}, {"role": "Head Nurse"}, {
            "agent": "PATIENT_CARE", "mode": "read_only", "summary": {"patients": 1},
            "records": [{"patient_id": "fixture", "acuity_level": "fixture", "address": "omit"}],
            "notice": "read only", "unexpected": "omit",
        })
        self.assertEqual(set(workspace["records"][0]), {"patient_id", "acuity_level"})
        self.assertNotIn("unexpected", workspace)


if __name__ == "__main__":
    unittest.main()
