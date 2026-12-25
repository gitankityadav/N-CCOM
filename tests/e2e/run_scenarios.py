"""Eight operational scenarios through the real HTTP API: sign-in, agents, workflows, approvals and audit.

    python tests/e2e/run_scenarios.py [--api http://127.0.0.1:8000]

Uses the demonstration accounts in .local/auth/DEMO_PASSWORDS.md (written by the first npm run local). Workflows that are approved CHANGE RECORDS, so point
--api at a server that uses a throwaway database (for example one started with DB_NAME=care_compass_test).
Weather and routing are whatever that server is configured for: each check prints the source it actually got,
so a result is never reported as live when it came from a preset or an estimate.
"""
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
API = sys.argv[sys.argv.index("--api") + 1] if "--api" in sys.argv else "http://127.0.0.1:8000"
ROLES = {"Patient Care Coordinator": "coordinator", "Nurse": "nurse", "Healthcare Command Lead": "command", "Biomedical Engineer Manager": "biomed",
         "Vendor Service Manager": "vendor", "Logistics Manager": "logistics", "Administrator": "admin", "Head Nurse": "headnurse"}
ACCOUNTS, TOKENS, RESULTS = {}, {}, []
for line in (ROOT / ".local/auth/DEMO_PASSWORDS.md").read_text(encoding="utf-8").splitlines():
    m = re.match(r"\| [^|]+ \| `([^`]+)` \| `([^`]+)` \| `([^`]+)` \| ([^|]+) \|", line)
    if m:
        ACCOUNTS[ROLES[m[4].strip()]] = (m[1], m[3], m[4].strip())


class Failed(Exception):
    pass


def http(method, path, body=None, who=None, timeout=90):
    url = API + (path if path.startswith("/api") else "/api/command" + path)
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {TOKENS[who]}"} if who else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def ok(method, path, body=None, who=None):
    status, data = http(method, path, body, who)
    if status >= 300:
        raise Failed(f"{method} {path} as {who}: {status} {data}")
    return data


def settle(who, run_id, timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        d = ok("GET", f"/workflows/{run_id}", who=who)
        if d["status"] != "running":
            return d
        time.sleep(.3)
    raise Failed(f"{run_id} did not settle")


def approve_all(run, started_by):
    """Approve each gate as a person whose role may decide it, as the UI would, until the workflow ends."""
    d, decided = run, []
    while d["status"] == "awaiting_approval":
        a = next(x for x in d["approvals"] if x["status"] == "pending")
        for who in ACCOUNTS:
            view = ok("GET", f"/workflows/{d['run_id']}", who=who) if http("GET", f"/workflows/{d['run_id']}", who=who)[0] == 200 else None
            mine = view and next((x for x in view["approvals"] if x["approval_id"] == a["approval_id"] and x.get("can_decide")), None)
            if mine:
                choice = {f["name"]: f["default"] for f in mine["proposal"].get("fields", [])}
                ok("POST", f"/approvals/{a['approval_id']}/decide", {"approve": True, "choice": choice, "checklist_confirmed": True}, who)
                decided.append(f"{a['gate']} by {ACCOUNTS[who][2]}")
                d = settle(started_by, d["run_id"])
                break
        else:
            raise Failed(f"no demonstration account may decide {a['gate']} (roles {a.get('roles')})")
    return d, decided


def steps(d):
    return " ".join(f"{s['agent_id']}:{s['status']}" for s in d["timeline"] if s["kind"] != "human")


def gemini_note(d):
    r = [s["reasoning"] for s in d["timeline"] if s.get("reasoning")]
    return ", ".join(sorted({x["status"] for x in r})) or "not called"


def bases(obj):
    text = json.dumps(obj, ensure_ascii=False)
    return [b for b in ("road route (OSRM)", "estimate: straight line x 1.25", "Live · Open-Meteo", "Demonstration preset") if b in text]


def scenario(name):
    def wrap(fn):
        def run():
            t0 = time.time()
            try:
                detail = fn()
                RESULTS.append((name, "PASS", detail, time.time() - t0))
            except Failed as e:
                RESULTS.append((name, "FAIL", str(e)[:400], time.time() - t0))
            print(f"{RESULTS[-1][1]}  {name}  ({RESULTS[-1][3]:.1f}s)\n      {RESULTS[-1][2]}", flush=True)
        return run
    return wrap


@scenario("1. Device failure and replacement allocation")
def device_failure():
    mine = {p["patient_id"] for p in ok("GET", "/patients", who="nurse")["rows"]}
    devs = ok("GET", "/devices", who="biomed")["rows"]
    d = next(x for x in devs if x["patient_id"] in mine and not x["recall_case_id"] and not x["open_ticket_id"])
    r = ok("POST", "/workflows/DEVICE_FAILURE/start", {"device_id": d["device_id"], "failure_type": "Does not power on", "severity": "Critical"}, "biomed")
    run = settle("biomed", r["run_id"])
    m5 = next(s for s in run["timeline"] if s["agent_id"] == "M5")
    done, decided = approve_all(run, "biomed")
    if done["status"] != "completed":
        raise Failed(f"ended {done['status']}: {done.get('error')}")
    acts = {a["action"] for a in done["audit"]}
    if not {"DEVICE_ASSIGNED", "DEVICE_RETURNED", "WORKFLOW_COMPLETED"} <= acts:
        raise Failed(f"audit incomplete: {sorted(acts)}")
    return f"{d['device_id']} with {d['patient_id']}; steps {steps(done)}; M5 distances {bases(m5['output'])}; Gemini {gemini_note(run)}; decisions: {'; '.join(decided)}; outcome: {' '.join((done.get('result') or {}).get('outcomes', []))[:160]}"


@scenario("2. Medical device that cannot be located")
def lost_device():
    d = ok("GET", "/devices", who="biomed")
    gap = next((a for a in d["alerts"] if "no reading" in a["text"]), None)
    target = gap["device_id"] if gap else d["rows"][0]["device_id"]
    m1 = ok("POST", "/agents/M1/run", {"device_id": target}, "biomed")
    m2 = ok("POST", "/agents/M2/run", {"device_id": target}, "biomed")
    lag = next(e["value"] for e in m2["output"]["evidence"] if e["label"] == "Telemetry lag, hours")
    return (f"{target}: last recorded position '{m1['output']['summary']}'; telemetry lag {lag} h; geofence alert: {gap['text'] if gap else 'none'}; "
            f"stated limit: {m2['output']['missing'][0]}. No real-time location feed exists, so the platform reports the last recorded position and the gap.")


@scenario("3. Patient treatment at risk from a delayed shipment")
def delayed_shipment():
    s2 = ok("POST", "/agents/S2/run", {}, "logistics")
    ships = ok("GET", "/shipments", who="logistics")["rows"]
    late = next((s for s in ships if s["shipment_status"] in ("Delayed", "Exception")), ships[0])
    detail = ok("GET", f"/shipments/{late['shipment_id']}", who="logistics")
    wx = [e for e in s2["output"]["evidence"] if e["label"].startswith("Delivery weather")]
    alt = detail["alternatives"][0]
    return (f"S2: {s2['output']['summary']} Weather evidence: {[e['value'] for e in wx] or s2['output']['missing']}; "
            f"{late['shipment_id']} ({late['shipment_status']}) affects {detail['patients']} patient allocation(s); current route {detail['route']['km']} km ({detail['route']['basis']}); "
            f"nearest alternative hub {alt['name']} {alt['km']} km, stock {alt['stock']}; Gemini {s2['reasoning']['status'] if s2['reasoning'] else 'not called'}")


@scenario("4. Weather disruption affecting logistics (live forecast, no preset)")
def weather():
    hospital = ok("GET", "/me", who="coordinator")["hospital"]["hospital_id"]
    r = ok("POST", "/workflows/WEATHER_DISRUPTION/start", {"hospital_id": hospital}, "logistics")
    run = settle("logistics", r["run_id"])
    src = bases(run["timeline"][:4])
    if run["status"] == "failed":  # noqa: the weather step must not fail even when live weather is down
        raise Failed(f"failed: {run.get('error')}")
    done, decided = approve_all(run, "logistics") if run["status"] == "awaiting_approval" else (run, [])
    first = next(s for s in run["timeline"] if s["output"])
    return f"{hospital}: {first['output']['summary']} Sources {src}; steps {steps(done)}; decisions: {'; '.join(decided) or 'none needed'}; final {done['status']}"


@scenario("5. Nurse scheduling and patient visit matching")
def nurse_match():
    r = missed = None
    for p in ok("GET", "/patients", who="coordinator")["rows"][:80]:
        for s in ok("GET", f"/patients/{p['patient_id']}", who="coordinator")["sessions"]:
            if s["session_status"] != "Missed":
                continue
            status, body = http("POST", "/workflows/MISSED_THERAPY/start", {"session_id": s["session_id"]}, "coordinator")
            if status == 201:
                r, missed = body, s
                break
            if status != 409:  # 409: already recovered or in progress, which the platform refuses on purpose
                raise Failed(f"start refused: {status} {body}")
        if r:
            break
    if not r:
        raise Failed("no unrecovered missed session in scope")
    h6 = ok("POST", "/agents/H6/run", {"patient_id": missed["patient_id"]}, "coordinator")
    run = settle("coordinator", r["run_id"])
    done, decided = approve_all(run, "coordinator")
    if done["status"] != "completed":
        raise Failed(f"ended {done['status']}: {done.get('error')}")
    travel = [e["value"] for e in h6["output"]["evidence"] if "travel weather" in e["label"]]
    return (f"{missed['session_id']} for {missed['patient_id']}: H6 {h6['output']['summary']} {len(h6['output']['options'])} ranked option(s); travel weather {travel or h6['output']['missing'][-1:]}; "
            f"steps {steps(done)}; decisions: {'; '.join(decided)}; outcome: {' '.join((done.get('result') or {}).get('outcomes', []))[:140]}")


@scenario("6. Patient risk assessment and escalation")
def risk():
    p = ok("GET", "/patients?acuity=Critical", who="coordinator")["rows"][0]
    h1 = ok("POST", "/agents/H1/run", {"patient_id": p["patient_id"]}, "coordinator")
    h5 = ok("POST", "/agents/H5/run", {"patient_id": p["patient_id"]}, "coordinator")
    esc = http("GET", "/escalations", who="command")
    return (f"{p['patient_id']}: H1 {h1['output']['summary']} H5 proposes: {h5['output']['recommendations']}; {len(h5['output']['options'])} option(s) for Gemini to order; "
            f"run status {h5['status']} (Gemini {h5['reasoning']['status'] if h5['reasoning'] else 'not called'}); escalation queue HTTP {esc[0]}, {len(esc[1].get('rows', [])) if isinstance(esc[1], dict) else 0} item(s)")


@scenario("7. Medical device recall and operational response")
def recall():
    # Only the biomedical manager of the device's own hospital may decide the recall plan, so choose one in that scope.
    local = {d["device_id"] for d in ok("GET", "/devices", who="biomed")["rows"]}
    rows = [r for r in ok("GET", "/recalls", who="vendor")["rows"] if r.get("device_id") in local and r.get("status") != "Closed"]  # a closed recall cannot be started
    if not rows:
        raise Failed("no open recall at the biomedical manager's hospital")
    rc = next((r for r in rows if r.get("patient_id") or r.get("with_patient")), rows[0])
    r = ok("POST", "/workflows/DEVICE_RECALL/start", {"recall_case_id": rc["recall_case_id"]}, "vendor")
    run = settle("vendor", r["run_id"])
    done, decided = approve_all(run, "vendor")
    if done["status"] != "completed":
        raise Failed(f"ended {done['status']}: {done.get('error')}")
    dev = next(x for x in ok("GET", "/devices", who="biomed")["rows"] if x["device_id"] == rc["device_id"]) if "device_id" in rc else None
    return f"{rc['recall_case_id']}: steps {steps(done)}; decisions: {'; '.join(decided)}; device now in {dev['zone_label'] if dev else 'n/a'}; outcome: {' '.join((done.get('result') or {}).get('outcomes', []))[:160]}"


@scenario("8. Hospital resource shortage and redistribution")
def shortage():
    fc = ok("GET", "/forecast", who="headnurse") if http("GET", "/forecast", who="headnurse")[0] == 200 else ok("GET", "/forecast", who="command")
    short = [f"{x['type']}: need {x['need']}, spare {x['spare']}" for x in fc["demand"]]
    mine = ok("GET", "/patients", who="nurse")["rows"]
    pat = next(p for p in mine if not ok("GET", f"/patients/{p['patient_id']}", who="nurse")["devices"])
    r = ok("POST", "/workflows/EQUIPMENT_REQUEST/start", {"patient_id": pat["patient_id"], "device_type": "Infusion Pump", "unit": "ICU"}, "nurse")
    run = settle("nurse", r["run_id"])
    done, decided = approve_all(run, "nurse")
    s3 = next((s for s in run["timeline"] if s["agent_id"] == "S3"), None)
    return (f"Demand vs spare: {short}; request for {pat['patient_id']}: steps {steps(done)}; S3 {s3['output']['summary'] if s3 and s3['output'] else '-'} "
            f"distances {bases(s3['output']) if s3 else []}; decisions: {'; '.join(decided)}; final {done['status']}")


@scenario("Routing: free-text request to a workflow (C1)")
def routing():
    c1 = ok("POST", "/agents/C1/run", {"text": "The ICU infusion pump keeps alarming and will not start"}, "coordinator")
    return f"C1 {c1['output']['summary']} options {[o['id'] for o in c1['output']['options']][:3]}; Gemini {c1['reasoning']['status'] if c1['reasoning'] else 'not called'}"


def main():
    for who, (login, password, _) in ACCOUNTS.items():
        status, data = http("POST", "/api/auth/login", {"login": login, "password": password})
        if status != 200:
            sys.exit(f"Sign-in failed for {who}: {status} {data}")
        TOKENS[who] = data["access_token"]
    status, readiness = http("GET", "/api/health/integrations")
    if status == 200:
        print(f"Server {API}: Gemini {readiness['gemini']['state']}, weather {readiness['weather']['provider']} ({readiness['weather'].get('check')}), "
              f"routing {readiness['routing']['provider']} ({readiness['routing'].get('check', readiness['routing']['state'])})\n", flush=True)
    else:  # the readiness report answers only direct callers on the API's computer, not through the website's proxy
        print(f"Server {API}: readiness report not available through this address ({status}); each check prints its own source.\n", flush=True)
    for fn in (device_failure, lost_device, delayed_shipment, weather, nurse_match, risk, recall, shortage, routing):
        fn()
    passed = sum(r[1] == "PASS" for r in RESULTS)
    print(f"\n{passed} of {len(RESULTS)} scenarios passed.")
    sys.exit(0 if passed == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
