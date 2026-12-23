"""Unit tests for agent reasoning contracts, weather parsing and road routing. No network and no model call is made:
the provider, Open-Meteo and OSRM are replaced by canned answers, so these tests prove the contracts, not live service."""
import io
import json
import time
import urllib.error
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from app.command import ai, routing, weather
from app.config import get_settings

GOOD = {"summary": "Two options are viable.", "key_factors": [{"evidence_ref": "E1", "why_it_matters": "It is with a patient."}],
        "considerations": ["Check supervision"], "suggested_next_step": "Ask the biomedical lead to choose.", "confidence": "medium"}
OPTS = [{"id": "DEV000002", "label": "Replacement DEV000002", "facts": "20 m"}, {"id": "TEC0001", "label": "Technician TEC0001", "facts": "12 km"}]
OUT = {"findings": ["f"], "evidence": [{"ref": "E1", "label": "a", "value": 1, "record_id": "PAT000001"}], "missing": [], "recommendations": ["r"]}


@pytest.fixture
def gemini(monkeypatch):
    s = get_settings().model_copy(update={"carecompass_enable_gemini": True, "google_genai_use_vertexai": True, "google_cloud_project": "p",
                                          "google_cloud_location": "global", "gemini_model": "std-model", "gemini_model_light": "light-model",
                                          "gemini_price_input_per_mtok": 1.0, "gemini_price_output_per_mtok": 4.0})
    monkeypatch.setattr(ai, "get_settings", lambda: s)
    monkeypatch.setattr(ai, "_record", lambda *a, **k: None)
    ai._cache.clear(); ai._calls.clear(); ai._last.clear()
    ai._failures, ai._open_until = 0, 0
    yield s
    ai._cache.clear(); ai._last.clear()
    ai._failures, ai._open_until = 0, 0


# ---------- output validation ----------
def ranked(*ids):
    return json.dumps({**GOOD, "ranked_options": [{"option_id": i, "rationale": "closest"} for i in ids]})


def test_ranking_must_use_only_eligible_options():
    ids = {o["id"] for o in OPTS}
    assert [r["option_id"] for r in ai.parse(ranked("TEC0001", "DEV000002"), {"E1"}, ids)["ranked_options"]] == ["TEC0001", "DEV000002"]
    for bad in (ranked("DEV999999"), ranked("TEC0001", "TEC0001"), json.dumps(GOOD)):
        with pytest.raises(ai.InvalidReasoning):
            ai.parse(bad, {"E1"}, ids)
    with pytest.raises(ai.InvalidReasoning):  # ranking when the rules gave no options
        ai.parse(ranked("DEV000002"), {"E1"}, None)


@pytest.mark.parametrize("text", ["Give 5 mg of the drug.", "Increase the dose overnight.", "Adjust the dosage."])
def test_dosing_advice_is_rejected(text):
    with pytest.raises(ai.InvalidReasoning):
        ai.parse(json.dumps({**GOOD, "considerations": [text]}), {"E1"}, None)


def test_recorded_history_in_factors_is_not_mistaken_for_a_claimed_action():
    raw = json.dumps({**GOOD, "key_factors": [{"evidence_ref": "E1", "why_it_matters": "The last service was completed in March."}],
                      "considerations": ["40 units are in stock."]})
    assert ai.parse(raw, {"E1"}, None)["summary"]
    with pytest.raises(ai.InvalidReasoning):
        ai.parse(json.dumps({**GOOD, "suggested_next_step": "The swap has been approved."}), {"E1"}, None)


def test_payload_is_compact_and_deidentified():
    big = {"findings": [f"f{i}" for i in range(30)], "missing": [], "recommendations": [], "options": OPTS * 6,
           "evidence": [{"ref": f"E{i}", "label": "x", "value": "v" * 999, "record_id": "PAT000001", "source": "patients"} for i in range(40)]}
    text, refs, ids = ai.payload_for(big)
    body = json.loads(text)
    assert len(body["evidence"]) == ai.MAX_EVIDENCE and len(refs) == ai.MAX_EVIDENCE and len(body["findings"]) == ai.MAX_FINDINGS
    assert all(len(e["value"]) <= ai.MAX_VALUE_CHARS for e in body["evidence"]) and len(body["eligible_options"]) == ai.MAX_OPTIONS
    assert "PAT000001" not in text and "record_id" not in text and "source" not in text and ids == {"DEV000002", "TEC0001"}


# ---------- reasoning call ----------
def test_light_tier_brief_and_options_reach_the_model(gemini):
    def fake(**kw):
        kw["on_usage"]({"input_tokens": 300, "output_tokens": 40, "thinking_tokens": 60})
        assert kw["model"] == "light-model" and "ranked_options" in kw["response_schema"]["required"]
        assert "Task: Compare options." in kw["system_instruction"] and ai.OPTIONS_RULE in kw["system_instruction"]
        return ranked("DEV000002")
    with patch.object(ai, "generate_structured", side_effect=fake):
        r = ai.reason("S3", "resp", {**OUT, "options": OPTS}, brief="Compare options.", tier="light")
    assert r["status"] == "available" and r["model"] == "light-model" and r["tier"] == "light"
    assert r["ranked_options"][0]["option_id"] == "DEV000002"
    assert (r["input_tokens"], r["output_tokens"], r["thinking_tokens"]) == (300, 40, 60)
    assert r["estimated_cost_usd"] == pytest.approx((300 * 1 + 100 * 4) / 1e6)


def test_standard_tier_without_options_uses_the_plain_schema(gemini):
    with patch.object(ai, "generate_structured", return_value=json.dumps(GOOD)) as call:
        r = ai.reason("H5", "resp", OUT)
    assert r["status"] == "available" and call.call_args.kwargs["model"] == "std-model"
    assert "ranked_options" not in call.call_args.kwargs["response_schema"]["properties"]


def test_corrective_retry_adds_usage_and_cache_hit_costs_nothing(gemini):
    answers = iter([ranked("NOPE"), ranked("TEC0001")])
    def fake(**kw):
        kw["on_usage"]({"input_tokens": 100, "output_tokens": 10, "thinking_tokens": None})
        return next(answers)
    with patch.object(ai, "generate_structured", side_effect=fake) as call:
        first = ai.reason("M5", "resp", {**OUT, "options": OPTS})
        second = ai.reason("M5", "resp", {**OUT, "options": OPTS})
    assert call.call_count == 2 and first["input_tokens"] == 200 and first["output_tokens"] == 20
    assert second["cached"] and second["input_tokens"] == 0 and second["estimated_cost_usd"] == 0


def test_every_decision_is_recorded_including_cache_and_skips(gemini, monkeypatch):
    seen = []
    monkeypatch.setattr(ai, "_record", lambda agent, model, state, code, *a, **k: seen.append((agent, state, code)))
    with patch.object(ai, "generate_structured", return_value=json.dumps(GOOD)):
        ai.reason("H5", "r", OUT); ai.reason("H5", "r", OUT)
    ai._calls.extend([time.time()] * gemini.carecompass_ai_max_calls_per_minute)
    ai.reason("H5", "r", {**OUT, "findings": ["other"]})
    assert seen == [("H5", "ok", None), ("H5", "cache_hit", None), ("H5", "skipped", "local_rate_limit")]


def test_cost_is_unknown_without_prices(monkeypatch):
    s = get_settings().model_copy(update={"gemini_price_input_per_mtok": 0.0, "gemini_price_output_per_mtok": 0.0})
    monkeypatch.setattr(ai, "get_settings", lambda: s)
    assert ai.estimate_cost({"input_tokens": 1000, "output_tokens": 10}) is None


# ---------- weather ----------
def open_meteo_body(now):
    t0 = int(now.timestamp())
    return {"timezone": "America/New_York", "timezone_abbreviation": "GMT-5", "utc_offset_seconds": -18000,
            "current": {"time": t0, "temperature_2m": 45.9, "precipitation": 0.0, "wind_gusts_10m": 17.4, "visibility": 23400, "weather_code": 3},
            "hourly": {"time": [t0 + 3600 * i for i in range(4)], "temperature_2m": [45, 44, 40, 38], "precipitation_probability": [0, 10, 90, 95],
                       "precipitation": [0, 0, 4, 6], "wind_gusts_10m": [10, 20, 55, 30], "visibility": [20000, 20000, 3000, 9000], "weather_code": [3, 3, 65, 63]},
            "daily": {"time": [t0 - 3600 * 10, t0 + 3600 * 14], "weather_code": [3, 65], "temperature_2m_max": [50.5, 60], "temperature_2m_min": [29.1, 49.8],
                      "precipitation_sum": [0, 30.7], "precipitation_probability_max": [0, 100], "wind_gusts_10m_max": [20.1, 56.8]}}


def test_open_meteo_answer_keeps_current_hourly_and_daily_apart():
    now = datetime(2026, 12, 23, 15, tzinfo=timezone.utc)
    f = weather._parse(open_meteo_body(now), now)
    assert f["timezone"] == "America/New_York" and len(f["hours"]) == 4 and f["hours"][0]["at"] == now.isoformat()
    assert f["current"]["kind"].startswith("current conditions") and f["current"]["conditions"] == "overcast" and f["current"]["level"] == "go"
    assert [d["date"] for d in f["daily"]] == ["2026-12-23", "2026-12-24"]
    assert f["daily"][1]["level"] == "no-go" and "gusts 57 mph" in f["daily"][1]["reasons"]
    assert weather.worst({"hours": [{**h, **weather.assess(h)} for h in f["hours"]]}, 4)["level"] == "no-go"


@pytest.fixture
def live_weather(monkeypatch):
    s = get_settings().model_copy(update={"carecompass_weather_provider": "open-meteo"})
    monkeypatch.setattr(weather, "get_settings", lambda: s)
    weather._cache.clear(); weather._last.clear(); weather._down_until = 0
    yield
    weather._cache.clear(); weather._last.clear(); weather._down_until = 0


def test_weather_is_cached_and_rate_limits_pause_requests(live_weather):
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    with patch.object(weather, "_get", return_value=open_meteo_body(now)) as get:
        a, b = weather.forecast(10.0, 20.0), weather.forecast(10.0, 20.0)
    assert get.call_count == 1 and not a.get("cached") and b["cached"] and a["source"] == "open-meteo"
    limited = urllib.error.HTTPError("u", 429, "Too Many Requests", {}, io.BytesIO())
    with patch.object(weather, "_get", side_effect=limited) as get:
        for _ in range(2):
            with pytest.raises(weather.WeatherUnavailable, match="rate-limiting"):
                weather.forecast(11.0, 21.0)
    assert get.call_count == 1 and weather.status()["state"] == "paused after a failure" and weather._last["error"] == "http_429"


# ---------- routing ----------
@pytest.fixture
def osrm(monkeypatch):
    s = get_settings().model_copy(update={"carecompass_routing_provider": "osrm"})
    monkeypatch.setattr(routing, "get_settings", lambda: s)
    routing._cache.clear(); routing._last.clear(); routing._down_until = 0
    yield
    routing._cache.clear(); routing._last.clear(); routing._down_until = 0


A, B, C = (42.36, -71.059), (40.713, -74.006), (41.878, -87.63)


def test_many_pairs_use_one_table_request_and_are_cached(osrm):
    body = {"code": "Ok", "distances": [[342655.6, 1500000.0]], "durations": [[16634, 54000]]}
    with patch.object(routing, "_fetch", return_value=body) as fetch:
        r = routing.drive_many([(A, B), (A, C)])
        again = routing.drive(A, B)
    assert fetch.call_count == 1 and r[(A, B)] == {"km": 342.7, "eta_min": 277, "basis": routing.OSRM_BASIS} and r[(A, C)]["km"] == 1500.0
    assert again == r[(A, B)]


def test_routing_failure_falls_back_to_labelled_estimates_and_pauses(osrm):
    with patch.object(routing, "_fetch", side_effect=urllib.error.URLError("down")) as fetch:
        first, second = routing.drive(A, B), routing.drive(A, C)
    assert fetch.call_count == 1 and first["basis"] == routing.ESTIMATE_BASIS == second["basis"]
    assert routing.status()["state"] == "paused after a failure"


def test_invalid_coordinates_are_never_sent(osrm):
    with patch.object(routing, "_fetch") as fetch:
        r = routing.drive_many([(None, B), ((0, 0), B), ((95.0, 10.0), B)])
    fetch.assert_not_called()
    assert all(v["km"] is None and v["basis"] == "no valid coordinates" for v in r.values())


def test_estimate_provider_stays_offline(monkeypatch):
    s = get_settings().model_copy(update={"carecompass_routing_provider": "estimate"})
    monkeypatch.setattr(routing, "get_settings", lambda: s)
    routing._cache.clear()
    with patch.object(routing, "_fetch") as fetch:
        assert routing.drive(A, B)["basis"] == routing.ESTIMATE_BASIS
    fetch.assert_not_called()
