"""Latency and light-load figures from a running local copy: python tests/performance/measure.py"""
import json
import statistics as st
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import API, http, login  # noqa: E402

C = f"{API}/api/command"
PLAN = {"Biomedical Engineer Manager": ["/home", "/devices", "/gaps/device", "/work-orders", "/forecast", "/workflows"], "Patient Care Coordinator": ["/home", "/patients", "/visits?preset=storm", "/gaps/care"],
        "Logistics Manager": ["/home", "/shipments", "/supply", "/region"], "Healthcare Command Lead": ["/home", "/analytics", "/escalations", "/compliance"], "Head Nurse": ["/home", "/workforce", "/handover"]}
tok = {r: login(r) for r in PLAN}


def one(role, path, method="GET", body=None):
    t = time.perf_counter()
    code = http(method, C + path, body, tok[role])[0]
    return (time.perf_counter() - t) * 1000, code


def pct(v, p):
    return sorted(v)[min(len(v) - 1, int(len(v) * p))]


print("| Request | Role | Median ms | 95th percentile ms |\n|---|---|---|---|")
for role, paths in PLAN.items():
    for path in paths:
        v = [one(role, path)[0] for _ in range(25)]
        print(f"| GET {path} | {role} | {st.median(v):.0f} | {pct(v, .95):.0f} |")
for a in ("M2", "M4", "H2", "S2"):
    role = {"H2": "Patient Care Coordinator", "S2": "Logistics Manager"}.get(a, "Biomedical Engineer Manager")
    v = [one(role, f"/agents/{a}/run?explain=false", "POST", {})[0] for _ in range(15)]
    print(f"| Agent {a}, rules only | {role} | {st.median(v):.0f} | {pct(v, .95):.0f} |")
jobs = [(r, p) for r, ps in PLAN.items() for p in ps] * 20
for workers in (1, 10, 25):
    t = time.perf_counter()
    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(lambda j: one(*j), jobs))
    took = time.perf_counter() - t
    lat = [x[0] for x in res]
    print(json.dumps({"concurrent_users": workers, "requests": len(res), "failed": sum(x[1] != 200 for x in res), "per_second": round(len(res) / took), "median_ms": round(st.median(lat)), "p95_ms": round(pct(lat, .95))}))
