"""Weather provider (Open-Meteo) with clearly labelled demonstration presets and rule-based visit advice.

Live answers carry three kinds of data, kept apart: "current" conditions (Open-Meteo's latest model analysis for the
point, with its own timestamp), hourly forecast hours (UTC), and a daily outlook (local dates in the point's timezone).
Agents and Gemini receive these values as evidence; nothing here is inferred or invented.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from app.config import get_settings

URL = "https://api.open-meteo.com/v1/forecast"
HOURLY = "temperature_2m,precipitation_probability,precipitation,wind_gusts_10m,visibility,weather_code"
CURRENT = "temperature_2m,precipitation,wind_gusts_10m,visibility,weather_code"
DAILY = "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,wind_gusts_10m_max"
CACHE_SECONDS = 900
# WMO weather interpretation codes, as documented by Open-Meteo.
WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "depositing rime fog",
       51: "light drizzle", 53: "drizzle", 55: "dense drizzle", 56: "light freezing drizzle", 57: "freezing drizzle",
       61: "light rain", 63: "rain", 65: "heavy rain", 66: "light freezing rain", 67: "freezing rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers",
       82: "violent showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm",
       96: "thunderstorm with hail", 99: "thunderstorm with heavy hail"}


def describe(code) -> str:
    return WMO.get(int(code or 0), f"weather code {code}")
PRESETS = {
    "clear": ("Clear evening", dict(temp_f=58, rain=5, gust=8, vis=10, code=0)),
    "rain": ("Heavy rain", dict(temp_f=52, rain=90, gust=28, vis=3, code=65)),
    "storm": ("Thunderstorm and high wind", dict(temp_f=61, rain=95, gust=62, vis=1.5, code=95)),
    "ice": ("Freezing rain and ice", dict(temp_f=28, rain=85, gust=24, vis=2, code=67)),
    "heat": ("Extreme heat", dict(temp_f=106, rain=0, gust=10, vis=10, code=0)),
    "fog": ("Dense fog", dict(temp_f=45, rain=10, gust=4, vis=0.2, code=45)),
}
_cache: dict[tuple, tuple[float, dict]] = {}
_lock = threading.Lock()
_down_until = 0.0  # after a failure, answer at once for a while instead of repeating the timeout
_last: dict = {}


class WeatherUnavailable(RuntimeError):
    pass


def assess(h: dict) -> dict:
    """Placeholder operational thresholds; clinical and safety leads must set the real ones."""
    score, why = 0, []
    def add(points, text):
        nonlocal score
        score += points
        why.append(text)
    if h["code"] in (56, 57, 66, 67):
        add(60, "freezing rain or ice")
    if h["code"] >= 95:
        add(45, "thunderstorm")
    if h["code"] in (71, 73, 75, 77, 85, 86):
        add(35, "snow")
    if h["gust"] >= 50:
        add(40, f"gusts {round(h['gust'])} mph")
    elif h["gust"] >= 35:
        add(20, f"gusts {round(h['gust'])} mph")
    if h["rain"] >= 80 and h["code"] >= 60:
        add(25, f"heavy precipitation likely ({round(h['rain'])}%)")
    if h["vis"] < 0.5:
        add(45, "visibility under half a mile")
    if h["temp_f"] >= 103:
        add(35, f"extreme heat {round(h['temp_f'])}°F")
    elif h["temp_f"] <= 10:
        add(35, f"extreme cold {round(h['temp_f'])}°F")
    elif h["temp_f"] <= 25:
        add(15, f"cold {round(h['temp_f'])}°F")
    score = min(100, score)
    return {"risk": score, "level": "no-go" if score >= 60 else "caution" if score >= 30 else "go",
            "reasons": why or ["no weather concern"]}


def _preset(name: str) -> dict:
    label, base = PRESETS[name]
    start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    hours = [{"at": (start + timedelta(hours=i)).isoformat(), **base} for i in range(72)]
    return {"source": "demonstration", "label": f"Demonstration preset: {label}", "hours": hours, "timezone": "UTC",
            "current": None, "daily": []}


def _get(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "CareCompass-local/2.0"})
    with urllib.request.urlopen(request, timeout=12) as response:  # the full 3-day forecast can take 5+ s on slow links
        return json.loads(response.read())


def _parse(body: dict, now: datetime) -> dict:
    """Turn an Open-Meteo answer (unix times) into hours, current conditions and a daily outlook."""
    h = body["hourly"]
    hours = []
    for i, stamp in enumerate(h["time"]):
        at = datetime.fromtimestamp(stamp, timezone.utc)
        if at >= now and h["temperature_2m"][i] is not None:
            hours.append({"at": at.isoformat(), "temp_f": h["temperature_2m"][i], "rain": h["precipitation_probability"][i] or 0,
                          "gust": h["wind_gusts_10m"][i] or 0, "vis": (h["visibility"][i] or 16000) / 1609, "code": h["weather_code"][i] or 0})
    if not hours:
        raise ValueError("empty forecast")
    offset = timedelta(seconds=int(body.get("utc_offset_seconds") or 0))
    current = None
    if c := body.get("current"):
        current = {"observed_at": datetime.fromtimestamp(c["time"], timezone.utc).isoformat(), "kind": "current conditions (model analysis)",
                   "temp_f": c.get("temperature_2m"), "precip_mm": c.get("precipitation"), "gust": c.get("wind_gusts_10m") or 0,
                   "vis": (c.get("visibility") or 16000) / 1609, "code": c.get("weather_code") or 0, "conditions": describe(c.get("weather_code"))}
        current.update(assess({**current, "rain": 0}))
    daily = []
    if d := body.get("daily"):
        for i, stamp in enumerate(d["time"]):
            day = {"date": (datetime.fromtimestamp(stamp, timezone.utc) + offset).date().isoformat(), "code": d["weather_code"][i] or 0,
                   "conditions": describe(d["weather_code"][i]), "temp_max_f": d["temperature_2m_max"][i], "temp_min_f": d["temperature_2m_min"][i],
                   "precip_mm": d["precipitation_sum"][i], "rain": d["precipitation_probability_max"][i] or 0, "gust": d["wind_gusts_10m_max"][i] or 0}
            # Daily risk uses the day's extremes; visibility is not forecast daily, so it is not scored here.
            worst_temp = day["temp_max_f"] if (day["temp_max_f"] or 0) >= 103 else day["temp_min_f"]
            day.update(assess({"code": day["code"], "gust": day["gust"], "rain": day["rain"], "vis": 10, "temp_f": worst_temp if worst_temp is not None else 60}))
            daily.append(day)
    return {"hours": hours, "current": current, "daily": daily, "timezone": body.get("timezone") or "UTC",
            "timezone_abbreviation": body.get("timezone_abbreviation")}


def _live(lat: float, lon: float) -> dict:
    global _down_until
    if get_settings().carecompass_weather_provider == "disabled":
        raise WeatherUnavailable("The weather provider is disabled in this environment.")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise WeatherUnavailable("The location has no valid coordinates.")
    key = (round(lat, 2), round(lon, 2))
    with _lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return {**hit[1], "cached": True}
    if time.time() < _down_until:
        raise WeatherUnavailable(_last.get("message") or "Live weather could not be reached. Choose a demonstration preset or try again in a minute.")
    query = urllib.parse.urlencode({"latitude": key[0], "longitude": key[1], "hourly": HOURLY, "current": CURRENT, "daily": DAILY,
                                    "forecast_days": 3, "timezone": "auto", "timeformat": "unixtime",
                                    "temperature_unit": "fahrenheit", "wind_speed_unit": "mph"})
    started = time.time()
    try:
        parsed = _parse(_get(f"{URL}?{query}"), datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0))
    except urllib.error.HTTPError as exc:
        limited = exc.code == 429
        _down_until = time.time() + (600 if limited else 60)
        message = ("Open-Meteo is rate-limiting this computer. Live weather resumes in about 10 minutes; demonstration presets still work."
                   if limited else "Live weather could not be reached. Choose a demonstration preset or try again.")
        _last.update(state="rate_limited" if limited else "unreachable", message=message, error=f"http_{exc.code}")
        raise WeatherUnavailable(message) from exc
    except Exception as exc:
        _down_until = time.time() + 60
        message = "Live weather could not be reached. Choose a demonstration preset or try again."
        _last.update(state="unreachable", message=message, error=type(exc).__name__)
        raise WeatherUnavailable(message) from exc
    fetched = datetime.now(timezone.utc).isoformat()
    _last.update(state="reachable", message=None, error=None, at=fetched, latency_ms=round((time.time() - started) * 1000))
    result = {"source": "open-meteo", "label": "Live · Open-Meteo", "fetched_at": fetched, "cached": False, **parsed}
    with _lock:
        if len(_cache) > 500:
            _cache.clear()
        _cache[key] = (time.time(), result)
    return result


def status() -> dict:
    provider = get_settings().carecompass_weather_provider
    state = "disabled" if provider == "disabled" else "paused after a failure" if time.time() < _down_until else _last.get("state", "configured, not used yet")
    return {"provider": provider, "state": state, "last_success_at": _last.get("at"), "last_error": _last.get("error"), "latency_ms": _last.get("latency_ms")}


def probe() -> dict:
    """One real request for a fixed public point (Boston city centre), bypassing the cache."""
    with _lock:
        _cache.pop((42.36, -71.06), None)
    try:
        f = _live(42.36, -71.06)
        return {**status(), "check": "ok", "timezone": f["timezone"], "hours": len(f["hours"]), "days": len(f["daily"])}
    except WeatherUnavailable as exc:
        return {**status(), "check": "unavailable", "message": str(exc)}


def forecast(lat: float, lon: float, preset: str | None = None) -> dict:
    data = _preset(preset) if preset else _live(lat, lon)
    return {**data, "hours": [{**h, **assess(h)} for h in data["hours"]]}


def at_time(data: dict, when: datetime) -> dict | None:
    """The forecast hour covering a visit, or None when the visit is beyond the forecast."""
    for h in data["hours"]:
        start = datetime.fromisoformat(h["at"])
        if start <= when < start + timedelta(hours=1):
            return h
    return None


def worst(data: dict, hours: int = 12) -> dict:
    return max(data["hours"][:hours], key=lambda h: h["risk"])
