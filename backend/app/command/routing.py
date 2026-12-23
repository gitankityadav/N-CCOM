"""Road distance and drive time between public points (distribution hubs and city centres).

Provider "osrm" asks an OSRM server's table service for many pairs in one request. Provider "estimate", and any OSRM
failure, falls back to the straight-line estimate, and every result says which basis it used. Patient home positions
are never sent: callers route only between hubs, hospitals and technician bases.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request

from app.config import get_settings

log = logging.getLogger("care_compass.routing")
CACHE_SECONDS, DOWN_SECONDS, TIMEOUT_SECONDS, MAX_POINTS = 24 * 3600, 120, 6, 90
OSRM_BASIS = "road route (OSRM)"
ESTIMATE_BASIS = "estimate: straight line x 1.25"

Point = tuple[float, float]
_cache: dict[tuple[Point, Point], tuple[float, dict]] = {}
_lock = threading.Lock()
_down_until = 0.0
_last: dict = {}


def valid(p) -> bool:
    try:
        lat, lon = float(p[0]), float(p[1])
    except (TypeError, ValueError, IndexError):
        return False
    return -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0)


def _key(p: Point) -> Point:
    return round(float(p[0]), 4), round(float(p[1]), 4)


def estimate(a: Point, b: Point, kmh: float = 80) -> dict:
    from app.command.core import km_between
    km = km_between(a, b) * 1.25
    return {"km": round(km, 1), "eta_min": round(km / kmh * 60), "basis": ESTIMATE_BASIS}


def _fetch(points: list[Point], sources: list[int], destinations: list[int]) -> dict:
    base = get_settings().carecompass_osrm_url.rstrip("/")
    coords = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in points)
    url = (f"{base}/table/v1/driving/{coords}?sources={';'.join(map(str, sources))}"
           f"&destinations={';'.join(map(str, destinations))}&annotations=distance,duration")
    request = urllib.request.Request(url, headers={"User-Agent": "CareCompass-local/2.0"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        body = json.loads(response.read())
    if body.get("code") != "Ok":
        raise ValueError(f"OSRM answered {body.get('code')}")
    return body


def drive_many(pairs: list[tuple[Point, Point]]) -> dict[tuple[Point, Point], dict]:
    """Route every (origin, destination) pair. Invalid points get km None and basis 'no valid coordinates'."""
    global _down_until
    out: dict = {}
    todo: list[tuple[Point, Point]] = []
    now = time.time()
    for a, b in pairs:
        if not (valid(a) and valid(b)):
            out[(a, b)] = {"km": None, "eta_min": None, "basis": "no valid coordinates"}
            continue
        k = (_key(a), _key(b))
        with _lock:
            hit = _cache.get(k)
        if hit and now - hit[0] < CACHE_SECONDS:
            out[(a, b)] = hit[1]
        else:
            todo.append((a, b))
    provider = get_settings().carecompass_routing_provider
    if todo and provider == "osrm" and now >= _down_until:
        origins = list(dict.fromkeys(_key(a) for a, _ in todo))
        dests = list(dict.fromkeys(_key(b) for _, b in todo))
        if len(origins) + len(dests) <= MAX_POINTS:
            started = time.time()
            try:
                body = _fetch(origins + dests, list(range(len(origins))), list(range(len(origins), len(origins) + len(dests))))
                dist, dur = body["distances"], body["durations"]
                with _lock:
                    for a, b in todo:
                        i, j = origins.index(_key(a)), dests.index(_key(b))
                        if dist[i][j] is None or dur[i][j] is None:
                            continue  # no road connection: fall back to the estimate below
                        r = {"km": round(dist[i][j] / 1000, 1), "eta_min": round(dur[i][j] / 60), "basis": OSRM_BASIS}
                        _cache[(_key(a), _key(b))] = (time.time(), r)
                        out[(a, b)] = r
                    if len(_cache) > 5000:
                        _cache.clear()
                _last.update(state="reachable", at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), latency_ms=round((time.time() - started) * 1000), error=None)
            except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, IndexError) as exc:
                code = getattr(exc, "code", None)
                _down_until = time.time() + (600 if code == 429 else DOWN_SECONDS)
                _last.update(state="unreachable", error="rate_limited" if code == 429 else type(exc).__name__)
                log.warning("OSRM unavailable (%s); using estimates", _last["error"])
    for a, b in todo:
        out.setdefault((a, b), estimate(a, b))
    return out


def drive(a: Point, b: Point) -> dict:
    return drive_many([(a, b)])[(a, b)]


def status() -> dict:
    s = get_settings()
    state = "offline estimate" if s.carecompass_routing_provider == "estimate" else \
        "paused after a failure" if time.time() < _down_until else _last.get("state", "configured, not used yet")
    return {"provider": s.carecompass_routing_provider, "state": state, "last_success_at": _last.get("at"), "last_error": _last.get("error"),
            "latency_ms": _last.get("latency_ms")}


def probe() -> dict:
    """One real request between two fixed public points (Boston and New York city centres)."""
    a, b = (42.360, -71.059), (40.713, -74.006)
    with _lock:
        _cache.pop((_key(a), _key(b)), None)
    r = drive(a, b)
    return {**status(), "check": "ok" if r["basis"] == OSRM_BASIS else "estimate", "sample": r}
