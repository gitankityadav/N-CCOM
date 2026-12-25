"""End-to-end tests of the command platform through HTTP, against real PostgreSQL."""
import json
import time
from unittest.mock import patch

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app import auth
from app.command import ai, workflows
from app.command.agents import AGENTS
from app.config import get_settings
from app.demo_accounts import DemoAccount, DemoAccountStore, hasher, serialize
from app.main import app
from app.permissions import load_policy
from app.security import throttle

pytestmark = pytest.mark.command_db
PASSWORD = "test-only-Password-1"
H = "HOSP0034"
PEOPLE = {
    "coordinator": {"name": "T Coordinator", "role": "Patient Care Coordinator", "hospitalId": H}, "nurse": {"name": "T Nurse", "role": "Nurse", "nurseId": "NUR00380"},
    "nurse2": {"name": "T Nurse Two", "role": "Nurse", "nurseId": "NUR00372"}, "command": {"name": "T Lead", "role": "Healthcare Command Lead"},
    "biomed": {"name": "T Biomed", "role": "Biomedical Engineer Manager", "hospitalId": H}, "biomed_other": {"name": "T Biomed Other", "role": "Biomedical Engineer Manager", "hospitalId": "HOSP0066"},
    "vendor": {"name": "T Vendor", "role": "Vendor Service Manager"}, "logistics": {"name": "T Logistics", "role": "Logistics Manager"}, "admin": {"name": "T Admin", "role": "Administrator"},
    "headnurse": {"name": "Emily Carter", "role": "Head Nurse", "employeeId": "NUR0001"}}


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    path = tmp_path_factory.mktemp("auth") / "accounts.json"
    digest = hasher.hash(PASSWORD)
    path.write_text(json.dumps(serialize([DemoAccount((f"{k}@test.local",), digest, p, "standard") for k, p in PEOPLE.items()])))
    before, auth._store = auth._store, DemoAccountStore(get_settings().model_copy(update={"carecompass_demo_accounts": "enabled", "carecompass_demo_accounts_file": str(path)}))
    # The pool cannot reopen in one process, and another module in this run starts the app again.
    with patch("app.main.pool.close"), TestClient(app) as client:
        tokens = {}
        for k in PEOPLE:
            r = client.post("/api/auth/login", json={"login": f"{k}@test.local", "password": PASSWORD})
            assert r.status_code == 200, r.text
            tokens[k] = r.json()["access_token"]

        def call(who, method, url, body=None):
            return client.request(method, url if url.startswith("/api") else "/api/command" + url, json=body, headers={"Authorization": f"Bearer {tokens[who]}"} if who else {})
        call.client, call.tokens = client, tokens
        yield call
    auth._store = before


@pytest.fixture
def db():
    s = get_settings()
    with psycopg.connect(s.database_url, sslmode=s.pgsslmode, row_factory=dict_row, autocommit=True) as conn:
        yield lambda q, p=None: conn.execute(q, p).fetchall()


def settle(api, who, run_id, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        d = api(who, "GET", f"/workflows/{run_id}").json()
        if d["status"] != "running":
            return d
        time.sleep(.05)
    raise AssertionError("workflow did not settle")


def begin(api, who, name, **body):
    r = api(who, "POST", f"/workflows/{name}/start", body)
    assert r.status_code == 201, r.text
    return settle(api, who, r.json()["run_id"])


def pending(d):
    return next(a for a in d["approvals"] if a["status"] == "pending")


def approve(api, who, d, choice=None, view=None):
    a = pending(api(who, "GET", f"/workflows/{d['run_id']}").json())  # the approver's own view of the options
    c = {f["name"]: f["default"] for f in a["proposal"]["fields"]} if choice is None else choice
    r = api(who, "POST", f"/approvals/{a['approval_id']}/decide", {"approve": True, "choice": c, "checklist_confirmed": True})
    assert r.status_code == 200, r.text
    return settle(api, view or who, d["run_id"])


# ---------- personas and access ----------
def test_every_persona_gets_its_own_home_and_navigation(api):
    homes, labels = set(), set()
    for who in ("coordinator", "nurse", "command", "biomed", "vendor", "logistics", "admin", "headnurse"):
        me = api(who, "GET", "/me").json()
        home = api(who, "GET", "/home").json()
        assert me["home"] == home["screen"] == me["screens"][0]
        homes.add(me["home"])
        labels.add(tuple(k["label"] for k in home["kpis"]))
    assert len(homes) == 8 and len(labels) == 8


@pytest.mark.parametrize("who,url", [("vendor", "/patients"), ("logistics", "/patients"), ("command", "/patients"), ("admin", "/patients"), ("nurse", "/work-orders"), ("nurse", "/procurement"), ("vendor", "/shipments"), ("coordinator", "/shipments"), ("logistics", "/work-orders"), ("biomed", "/admin/health"), ("command", "/admin/users"), ("nurse", "/admin/security")])
def test_restricted_apis_are_blocked(api, who, url):
    assert api(who, "GET", url).status_code == 403


def test_anonymous_and_tampered_tokens_are_rejected(api):
    assert api(None, "GET", "/me").status_code == 401
    head, sig = api.tokens["nurse"].split(".")
    import base64
    claims = json.loads(base64.urlsafe_b64decode(head + "=" * (-len(head) % 4)))
    claims["role"] = "Administrator"
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + "." + sig
    assert api.client.get("/api/command/admin/health", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_record_scope_hides_other_patients_and_hospitals(api, db):
    other = db("SELECT patient_id FROM patients WHERE assigned_nurse_id<>'NUR00380' AND hospital_id=%s LIMIT 1", (H,))[0]["patient_id"]
    away = db("SELECT patient_id FROM patients WHERE hospital_id<>%s LIMIT 1", (H,))[0]["patient_id"]
    dev = db("SELECT device_id FROM medical_devices WHERE hospital_id<>%s LIMIT 1", (H,))[0]["device_id"]
    assert api("nurse", "GET", f"/patients/{other}").status_code == 404
    assert api("coordinator", "GET", f"/patients/{other}").status_code == 200
    assert api("coordinator", "GET", f"/patients/{away}").status_code == 404
    assert api("nurse", "POST", "/agents/H1/run", {"patient_id": other}).status_code == 404
    assert api("biomed", "POST", "/agents/M1/run", {"device_id": dev}).status_code == 404
    assert api("biomed", "GET", "/devices?hospital_id=HOSP0066").status_code == 404
    assert {p["assigned_nurse_id"] for p in api("nurse", "GET", "/patients").json()["rows"]} == {"NUR00380"}


def test_generic_data_api_gives_new_roles_no_patient_tables(api):
    for who in ("coordinator", "command", "biomed", "vendor"):
        assert api(who, "GET", "/api/data/patients").status_code == 403


# ---------- agents ----------
def test_inventory_has_24_agents_each_used_by_a_persona():
    assert len(AGENTS) == 24
    used = {a for r in load_policy()["agents"].values() for a in r}
    assert used == set(AGENTS)


@pytest.mark.parametrize("agent_id", sorted(AGENTS))
def test_agent_returns_structured_evidence(api, agent_id):
    who = next(k for k in ("headnurse", "biomed", "logistics", "vendor", "admin", "coordinator") if agent_id in load_policy()["agents"][PEOPLE[k]["role"]])
    body = {"H": {"patient_id": "PAT001147"}, "M": {"device_id": "DEV001064"}}.get(agent_id[0], {})
    body = {"C1": {"text": "recall notice for a pump"}, "C4": {"device_id": "DEV001064"}, "S4": {"preset": "storm"}, "M6": {}}.get(agent_id, body)
    if agent_id == "S5":
        run = begin(api, "logistics", "WEATHER_DISRUPTION", hospital_id="HOSP0087", preset="clear")
        body, who = {"run_id": run["run_id"]}, "logistics"
    r = api(who, "POST", f"/agents/{agent_id}/run", body)
    assert r.status_code == 200, r.text
    out = r.json()["output"]
    assert out["summary"] and len({e["ref"] for e in out["evidence"]}) == len(out["evidence"])
    assert "first_name" not in r.text
    # Options are the rules' eligible alternatives: unique ids, each with a label and facts, only on reasoning agents.
    assert len({o["id"] for o in out["options"]}) == len(out["options"]) and all(o["label"] and o["facts"] for o in out["options"])
    assert AGENTS[agent_id].reasoning or not out["options"]


def test_agent_rejects_wrong_role_unknown_field_and_missing_input(api):
    assert api("vendor", "POST", "/agents/H1/run", {"patient_id": "PAT001147"}).status_code == 403
    assert api("nurse", "POST", "/agents/H1/run", {"patient_id": "PAT001147", "sql": "x"}).status_code == 422
    assert api("nurse", "POST", "/agents/H1/run", {"patient_id": "' OR 1=1 --"}).status_code == 422
    assert api("nurse", "POST", "/agents/H1/run", {}).status_code == 422


# ---------- Gemini layer ----------
GOOD = {"summary": "The pump needs attention.", "key_factors": [{"evidence_ref": "E1", "why_it_matters": "It is with a patient."}], "considerations": ["Check supervision"], "suggested_next_step": "Review the plan.", "confidence": "medium"}


@pytest.fixture
def gemini(monkeypatch):
    s = get_settings().model_copy(update={"carecompass_enable_gemini": True, "google_genai_use_vertexai": True, "google_cloud_project": "p", "google_cloud_location": "global", "gemini_model": "test-model"})
    monkeypatch.setattr(ai, "get_settings", lambda: s)
    ai._cache.clear(); ai._calls.clear(); ai._last.clear()
    ai._failures, ai._open_until = 0, 0
    yield s
    ai._cache.clear(); ai._last.clear()
    ai._failures, ai._open_until = 0, 0


OUT = {"findings": ["f"], "evidence": [{"ref": "E1", "label": "a", "value": 1, "record_id": "PAT000001"}], "missing": [], "recommendations": []}


def test_unconfigured_gemini_is_reported_and_never_faked():
    with patch.object(ai, "configured", return_value=False), patch.object(ai, "generate_structured", side_effect=AssertionError("must not be called")):
        r = ai.reason("H5", "r", OUT)
    assert r["status"] == "not_configured" and "summary" not in r


def test_valid_reasoning_is_accepted_cached_and_deidentified(gemini):
    with patch.object(ai, "generate_structured", return_value=json.dumps(GOOD)) as call:
        a, b = ai.reason("H5", "r", OUT), ai.reason("H5", "r", OUT)
    assert a["status"] == "available" and b["cached"] and call.call_count == 1
    assert "record_id" not in call.call_args.kwargs["prompt"] and "PAT000001" not in call.call_args.kwargs["prompt"]


@pytest.mark.parametrize("bad", ["not json", json.dumps({**GOOD, "extra": 1}), json.dumps({**GOOD, "key_factors": [{"evidence_ref": "E9", "why_it_matters": "x"}]}), json.dumps({**GOOD, "key_factors": []}), json.dumps({**GOOD, "summary": "The repair has been approved."})])
def test_invalid_reasoning_is_rejected_after_one_correction(gemini, bad):
    with patch.object(ai, "generate_structured", return_value=bad) as call:
        r = ai.reason("H5", "r", OUT)
    assert r["status"] == "unavailable" and r["error_code"] == "invalid_response" and call.call_count == 2


def test_timeout_opens_the_circuit_and_budget_is_enforced(gemini):
    from app.gemini_provider import GeminiTimedOut
    with patch.object(ai, "generate_structured", side_effect=GeminiTimedOut("t")):
        assert [ai.reason("H5", str(i), {**OUT, "findings": [i]})["error_code"] for i in range(4)] == ["timeout"] * 3 + ["circuit_open"]
    ai._open_until = 0
    ai._calls.extend([time.time()] * gemini.carecompass_ai_max_calls_per_minute)
    assert ai.reason("H5", "r", {**OUT, "findings": ["x"]})["error_code"] == "local_rate_limit"


def test_question_uses_gemini_tools_within_role_scope(api, gemini):
    def fake(**kw):
        names = [t["function"]["name"] for t in kw["tools"]]
        assert "agent_H1" not in names and "agent_M6" in names
        denied, _ = kw["tool_executor"]("agent_H1", {"patient_id": "PAT001147"})
        assert "error" in denied
        kw["tool_executor"]("agent_M6", {})
        return "Two orders are live.", ["agent_M6"]
    with patch("app.config.get_settings", return_value=gemini), patch("app.gemini_provider.generate_with_tools", side_effect=fake):
        r = api("vendor", "POST", "/ask", {"question": "How are my work orders?"}).json()
    assert r["mode"] == "gemini" and [a["agent"] for a in r["agents"]] == ["M6"]


def test_question_without_gemini_answers_from_records(api):
    r = api("logistics", "POST", "/ask", {"question": "Which stock is low?"}).json()
    assert r["mode"] == "rules" and r["agents"][0]["agent"] == "S2" and r["note"]


# ---------- workflows ----------
def test_device_failure_end_to_end(api, db):
    d = begin(api, "biomed", "DEVICE_FAILURE", device_id="DEV000946", failure_type="Performance degradation", severity="Critical")
    assert d["status"] == "awaiting_approval" and [s["agent_id"] for s in d["timeline"][:9]] == ["C1", "M1", "M2", "H3", "H1", "M4", "S3", "M5", "H5"]
    assert d["timeline"][8]["status"] == "degraded" and d["timeline"][8]["reasoning"]["status"] == "not_configured"
    assert api("biomed", "POST", "/workflows/DEVICE_FAILURE/start", {"device_id": "DEV000946"}).status_code == 409
    a = pending(d)
    new = a["proposal"]["fields"][0]["default"]
    assert api("vendor", "POST", f"/approvals/{a['approval_id']}/decide", {"approve": True}).status_code == 403
    assert api("biomed_other", "POST", f"/approvals/{a['approval_id']}/decide", {"approve": True}).status_code == 404
    assert api("biomed", "POST", f"/approvals/{a['approval_id']}/decide", {"approve": True, "choice": {"technician_id": "TEC999", "replacement_id": new}}).status_code == 422
    assert db("SELECT operational_status s FROM medical_devices WHERE device_id='DEV000946'")[0]["s"] == "Operational"
    d = approve(api, "biomed", d, {"technician_id": a["proposal"]["fields"][1]["default"], "replacement_id": new})
    assert db("SELECT operational_status s FROM medical_devices WHERE device_id='DEV000946'")[0]["s"] == "Maintenance"
    assert api("nurse", "POST", f"/approvals/{pending(d)['approval_id']}/decide", {"approve": True}).status_code == 404
    assert "checklist" in api("nurse2", "POST", f"/approvals/{pending(d)['approval_id']}/decide", {"approve": True}).json()["detail"]["error"]
    d = approve(api, "nurse2", d, view="biomed")
    assert d["status"] == "completed", d["error"]
    links = {r["device_id"]: r["active_status"] for r in db("SELECT device_id,active_status FROM device_patient_assignment WHERE patient_id='PAT003429'")}
    assert links == {"DEV000946": False, new: True}
    assert {"TICKET_OPENED", "DEVICE_ASSIGNED", "DEVICE_RETURNED", "DECISION_APPROVED", "WORKFLOW_COMPLETED"} <= {x["action"] for x in d["audit"]}

    t = db("SELECT ticket_id FROM service_tickets WHERE device_id='DEV000946' ORDER BY ticket_created_utc DESC LIMIT 1")[0]["ticket_id"]
    tech = api("vendor", "GET", f"/tickets/{t}/technicians").json()["rows"][0]["technician_id"]
    assert api("vendor", "POST", f"/tickets/{t}/begin").status_code == 409
    assert api("vendor", "POST", f"/tickets/{t}/schedule", {"technician_id": tech}).status_code == 200
    assert api("vendor", "POST", f"/tickets/{t}/begin").status_code == 200
    items = ["fault_confirmed", "work_performed", "safety_test", "device_cleaned"]
    for i in items[:3]:
        assert api("vendor", "POST", f"/tickets/{t}/evidence", {"item": i}).status_code == 200
    assert api("biomed", "POST", f"/tickets/{t}/close").status_code == 409
    assert api("vendor", "POST", f"/tickets/{t}/evidence", {"item": items[3]}).status_code == 200
    assert api("vendor", "POST", f"/tickets/{t}/close").status_code == 403
    assert api("biomed", "POST", f"/tickets/{t}/close").json()["device_status"] == "Operational"
    assert next(x for x in api("biomed", "GET", "/devices").json()["rows"] if x["device_id"] == "DEV000946")["available"]


def test_device_recall_quarantines_and_stays_out_of_use(api, db):
    rc = db("SELECT recall_case_id FROM recall_cases WHERE scenario_id='DEMO'")[0]["recall_case_id"]
    d = approve(api, "biomed", begin(api, "vendor", "DEVICE_RECALL", recall_case_id=rc))
    d = approve(api, "nurse", d, view="biomed")
    assert d["status"] == "completed", d["error"]
    dev = next(x for x in api("biomed", "GET", "/devices").json()["rows"] if x["device_id"] == "DEV001064")
    assert dev["zone"] == "QUARANTINE" and not dev["with_patient"]
    assert db("SELECT count(*) n FROM risk_register WHERE patient_id='PAT001147' AND risk_type='Device recall' AND status='Open'")[0]["n"] >= 1
    assert api("biomed", "POST", "/devices/DEV001064/move", {"zone": "OR:store"}).status_code == 409


def test_weather_disruption_needs_two_personas(api, db):
    d = begin(api, "logistics", "WEATHER_DISRUPTION", hospital_id=H, preset="storm")
    a = pending(d)
    assert a["gate"] == "logistics_reroute" and any(s["action"] == "reroute" for s in a["proposal"]["table"])
    moving = [s for s in a["proposal"]["table"] if s["action"] == "reroute"][0]
    d = approve(api, "logistics", d)
    assert db("SELECT distribution_center_id c FROM logistics_shipments WHERE shipment_id=%s", (moving["shipment_id"],))[0]["c"] == moving["alt_id"]
    assert pending(d)["proposal"].get("restricted") and api("logistics", "POST", f"/approvals/{pending(d)['approval_id']}/decide", {"approve": True, "choice": {"strategy": "keep"}}).status_code == 403
    d = settle(api, "coordinator", d["run_id"])
    visits = pending(d)["proposal"]["table"]
    d = approve(api, "coordinator", d)
    assert d["status"] == "completed", d["error"]
    routine = next(v for v in visits if v["action"] == "Remote")
    assert db("SELECT delivery_mode m FROM therapy_sessions WHERE session_id=%s", (routine["session_id"],))[0]["m"] == "Remote"
    serious = [v for v in visits if v["action"] == "Person must decide"]
    assert all(not db("SELECT 1 FROM cc_visit_decisions WHERE session_id=%s", (v["session_id"],)) for v in serious)
    assert db("SELECT count(*) n FROM inventory WHERE available_qty<>on_hand_qty-reserved_qty")[0]["n"] == 0


def test_missed_therapy_with_a_nurse_change_needs_the_head_nurse(api, db):
    s = db("SELECT s.session_id,s.patient_id FROM therapy_sessions s JOIN patients p USING (patient_id) WHERE s.scenario_id='DEMO' AND session_status='Missed' AND p.assigned_nurse_id='NUR00380' LIMIT 1")[0]
    d = begin(api, "coordinator", "MISSED_THERAPY", session_id=s["session_id"])
    f = {x["name"]: x for x in pending(d)["proposal"]["fields"]}
    other = next(o["value"] for o in f["nurse_id"]["options"] if o["value"] != "NUR00380")
    before = db("SELECT nurse_id,current_patient_load l FROM nurses WHERE nurse_id=ANY(%s)", (["NUR00380", other],))
    d = approve(api, "coordinator", d, {"nurse_id": other, "hours": "24", "mode": "Remote"})
    assert pending(d)["gate"] == "head_nurse_assignment"
    assert api("coordinator", "POST", f"/approvals/{pending(d)['approval_id']}/decide", {"approve": True}).status_code == 403
    d = approve(api, "headnurse", d)
    assert d["status"] == "completed", d["error"]
    assert db("SELECT assigned_nurse_id n FROM patients WHERE patient_id=%s", (s["patient_id"],))[0]["n"] == other
    after = {r["nurse_id"]: r["l"] for r in db("SELECT nurse_id,current_patient_load l FROM nurses WHERE nurse_id=ANY(%s)", (["NUR00380", other],))}
    assert all(after[r["nurse_id"]] - r["l"] == (-1 if r["nurse_id"] == "NUR00380" else 1) for r in before)
    assert api("coordinator", "POST", "/workflows/MISSED_THERAPY/start", {"session_id": s["session_id"]}).status_code == 409


def test_equipment_request_and_rejection(api, db):
    p = db("SELECT patient_id FROM patients p WHERE assigned_nurse_id='NUR00380' AND discharge_status<>'Discharged' AND NOT EXISTS (SELECT 1 FROM device_patient_assignment a WHERE a.patient_id=p.patient_id AND a.active_status) LIMIT 2")
    d = begin(api, "nurse", "EQUIPMENT_REQUEST", patient_id=p[0]["patient_id"], device_type="Ultrasound", unit="Cardiology")
    d = approve(api, "nurse", approve(api, "headnurse", d))
    assert d["status"] == "completed", d["error"]
    assert db("SELECT count(*) n FROM device_patient_assignment WHERE patient_id=%s AND active_status", (p[0]["patient_id"],))[0]["n"] == 1
    d = begin(api, "nurse", "EQUIPMENT_REQUEST", patient_id=p[1]["patient_id"], device_type="Defibrillator", unit="ICU")
    a = pending(d)
    assert api("biomed", "POST", f"/approvals/{a['approval_id']}/decide", {"approve": False}).status_code == 422
    assert api("biomed", "POST", f"/approvals/{a['approval_id']}/decide", {"approve": False, "note": "No clinician order"}).status_code == 200
    assert api("biomed", "POST", f"/approvals/{a['approval_id']}/decide", {"approve": True, "choice": {"device_id": "x"}}).status_code == 409
    assert settle(api, "nurse", d["run_id"])["status"] == "rejected"


def test_loan_comes_from_the_nearest_hospital_when_none_is_local(db):
    from app.command import core
    from app.database import get_db_pool
    with get_db_pool().connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        r = core.replacement_options(cur, core.device(cur, "DEV001437"))
        t = core.technician_options(cur, core.device(cur, "DEV001437"))
    assert r["eligible"] and all(x["remote"] and x["km"] > 0 for x in r["eligible"])
    assert [x["km"] for x in r["eligible"]] == sorted(x["km"] for x in r["eligible"]) and t[0]["km"] is not None


def test_failed_action_rolls_back_completely(api, db):
    """The replacement is taken between the recommendation and bedside confirmation."""
    free = next(x for x in api("biomed", "GET", "/devices").json()["rows"] if x["with_patient"] and x["device_type"] == "Patient Monitor")
    d = begin(api, "biomed", "DEVICE_FAILURE", device_id=free["device_id"], severity="High")
    d = approve(api, "biomed", d)
    rep = db("SELECT context->'replacement'->>'device_id' r FROM cc_workflow_runs WHERE run_id=%s", (d["run_id"],))[0]["r"]
    db("UPDATE medical_devices SET operational_status='Offline' WHERE device_id=%s RETURNING 1", (rep,))
    d = approve(api, "headnurse", d)
    assert d["status"] == "failed" and "no longer available" in d["error"]
    assert db("SELECT count(*) n FROM device_patient_assignment WHERE device_id=%s AND active_status", (free["device_id"],))[0]["n"] == 1


def test_weather_provider_failure_is_reported_not_faked(api):
    d = begin(api, "logistics", "WEATHER_DISRUPTION", hospital_id="HOSP0001")
    assert d["status"] == "failed" and "weather" in d["error"].lower()


def test_restart_marks_running_work_as_interrupted(api, db):
    db("INSERT INTO cc_workflow_runs(run_id,workflow,title,status,subject_type,subject_id,started_by,started_role) VALUES ('RUN-INT-1','DEVICE_FAILURE','t','running','device','X','t','Administrator') RETURNING 1")
    assert workflows.recover_interrupted() >= 1
    assert db("SELECT status s FROM cc_workflow_runs WHERE run_id='RUN-INT-1'")[0]["s"] == "failed"


def test_concurrent_decisions_have_one_winner(api, db):
    from concurrent.futures import ThreadPoolExecutor
    d = begin(api, "logistics", "WEATHER_DISRUPTION", hospital_id="HOSP0066", preset="ice")
    url = f"/approvals/{pending(d)['approval_id']}/decide"
    with ThreadPoolExecutor(6) as ex:
        codes = list(ex.map(lambda _: api("logistics", "POST", url, {"approve": True, "choice": {"strategy": "none"}}).status_code, range(6)))
    assert sorted(codes) == [200] + [409] * 5


# ---------- other operations ----------
def test_procurement_needs_two_decisions_and_updates_stock(api, db):
    assert api("logistics", "POST", "/procurement/scan").json()["raised"] >= 1
    assert api("logistics", "POST", "/procurement/scan").json()["raised"] == 0
    r = db("SELECT * FROM cc_requisitions ORDER BY quantity LIMIT 1")[0]
    rid, stock = r["requisition_id"], db("SELECT available_qty a FROM inventory WHERE inventory_id=%s", (r["inventory_id"],))[0]["a"]
    assert api("logistics", "POST", f"/requisitions/{rid}/order", {"supplier_id": "SUP001"}).status_code == 409
    assert api("vendor", "POST", f"/requisitions/{rid}/need", {}).status_code == 403
    q = api("biomed", "POST", f"/requisitions/{rid}/need", {"quantity": 50}).json()["quotes"]
    assert all(x["synthetic"] for x in q)
    assert api("logistics", "POST", f"/requisitions/{rid}/order", {"supplier_id": q[0]["supplier_id"]}).status_code == 200
    assert api("logistics", "POST", f"/requisitions/{rid}/receive", {}).status_code == 200
    assert db("SELECT available_qty a FROM inventory WHERE inventory_id=%s", (r["inventory_id"],))[0]["a"] == stock + 50


def test_care_plan_visit_and_handover_writes(api, db):
    p = db("SELECT p.patient_id,e.therapy_episode_id e FROM patients p JOIN therapy_episodes e USING (patient_id) WHERE p.assigned_nurse_id='NUR00380' AND e.status='Active' AND p.discharge_status<>'Discharged' LIMIT 1")[0]
    assert api("nurse", "POST", f"/care-plans/{p['e']}", {"care_plan_tier": "Enhanced"}).status_code == 403
    assert api("coordinator", "POST", f"/care-plans/{p['e']}", {"care_plan_tier": "Enhanced", "follow_up_hours": 5, "mode": "Home visit"}).status_code == 200
    v = next(x for x in api("nurse", "GET", "/visits?preset=storm").json()["rows"] if not x["decision"])
    assert api("nurse", "POST", f"/visits/{v['session_id']}/decision", {"decision": "keep", "preset": "storm"}).status_code == 200
    assert api("nurse", "POST", f"/sessions/{v['session_id']}/status", {"status": "Completed"}).status_code == 200
    assert api("nurse", "POST", f"/sessions/{v['session_id']}/status", {"status": "Completed"}).status_code == 409
    n = api("nurse", "POST", "/handover", {"body": "Check the pump at 20:00", "patient_id": p["patient_id"]}).json()["note_id"]
    assert api("nurse2", "POST", f"/handover/{n}/acknowledge").status_code == 404
    assert api("headnurse", "POST", f"/handover/{n}/acknowledge").status_code == 200


def test_whatif_changes_nothing(api, db):
    count = lambda: db("SELECT (SELECT count(*) FROM audit_log)+(SELECT count(*) FROM therapy_sessions) n")[0]["n"]  # noqa: E731
    before = count()
    r = api("headnurse", "POST", "/whatif", {"absent_nurses": 3, "extra_critical": 8, "devices_down": 4, "preset": "ice"}).json()
    assert r["after"] < r["before"] and count() == before


# ---------- sessions and hardening ----------
def test_logout_revokes_the_token(api):
    t = api.client.post("/api/auth/login", json={"login": "vendor@test.local", "password": PASSWORD}).json()["access_token"]
    h = {"Authorization": f"Bearer {t}"}
    assert api.client.get("/api/command/me", headers=h).status_code == 200
    assert api.client.post("/api/auth/logout", headers=h).status_code == 200
    assert api.client.get("/api/command/me", headers=h).status_code == 401


def test_disabling_an_account_ends_its_session(api):
    assert api("admin", "POST", "/admin/users/biomed_other@test.local/disable").status_code == 200
    assert api("biomed_other", "GET", "/me").status_code == 401
    assert api("admin", "POST", "/admin/users/biomed_other@test.local/enable").status_code == 200
    assert api("biomed_other", "GET", "/me").status_code == 200
    assert api("admin", "POST", "/admin/users/admin@test.local/disable").status_code == 409


def test_brute_force_is_throttled_and_password_never_logged(api, db):
    codes = [api.client.post("/api/auth/login", json={"login": "logistics@test.local", "password": "wrong-Secret-77"}).status_code for _ in range(7)]
    throttle._fails.clear()
    assert codes == [401] * 5 + [429] * 2
    api.client.post("/api/auth/login", json={"login": "wrong-Secret-77", "password": "x"})
    throttle._fails.clear()
    assert not db("SELECT 1 FROM audit_log WHERE previous_value||new_value||performed_by||entity_id LIKE '%%wrong-secret-77%%' OR new_value LIKE '%%wrong-Secret-77%%'")


def test_headers_body_limit_cors_and_safe_errors(api):
    r = api("nurse", "GET", "/me")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY" and "default-src 'none'" in r.headers["content-security-policy"]
    assert api("nurse", "POST", "/ask", {"question": "x" * 1_100_000}).status_code == 413
    evil = api.client.options("/api/command/me", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in evil.headers
    with patch("app.command.api.ai.status", side_effect=RuntimeError("secret detail")):
        assert api.client.get("/api/health").status_code == 200


@pytest.mark.parametrize("payload", ["'; DROP TABLE patients; --", "%' OR '1'='1", "\\", "<script>alert(1)</script>"])
def test_search_inputs_are_parameterised(api, payload):
    from urllib.parse import quote
    for url in ("/patients?q=", "/audit?q="):
        r = api("coordinator", "GET", url + quote(payload))
        assert r.status_code == 200
        if url.startswith("/patients"):
            assert r.json()["rows"] == []


def test_admin_views_expose_no_secrets_or_patients(api):
    s = get_settings()
    for url in ("/admin/health", "/admin/security", "/admin/users", "/admin/runs", "/admin/errors"):
        t = api("admin", "GET", url).text
        assert s.db_password not in t and s.carecompass_session_secret not in t and "$argon2" not in t and "first_name" not in t


def test_nurse_can_open_a_run_before_its_patient_is_known(api, db):
    label = db("SELECT started_by s FROM cc_workflow_runs WHERE started_role='Nurse' AND started_by LIKE %s LIMIT 1", ("%NUR00380%",))[0]["s"]
    sql = "INSERT INTO cc_workflow_runs(run_id,workflow,title,status,subject_type,subject_id,started_by,started_role) VALUES (%s,'DEVICE_FAILURE','Early run','running','device',%s,%s,'Nurse') RETURNING run_id"
    db(sql, ("RUN-EARLY-0001", "EARLY-1", label)), db(sql, ("RUN-EARLY-0002", "EARLY-2", "Another Nurse (NUR00001)"))
    try:
        assert api("nurse", "GET", "/workflows/RUN-EARLY-0001").status_code == 200
        assert api("nurse", "GET", "/workflows/RUN-EARLY-0002").status_code == 404
    finally:
        db("DELETE FROM cc_workflow_runs WHERE run_id LIKE 'RUN-EARLY-%' RETURNING run_id")


def test_device_tokens_stay_out_of_the_access_log():
    import logging
    from app.security import RedactTokens
    r = logging.LogRecord("uvicorn.access", 20, "", 0, '%s - "%s %s HTTP/%s" %d', ("127.0.0.1:1", "GET", "/api/device/messages?patient_id=PAT000001&iot_token=abc.def", "1.1", 200), None)
    assert RedactTokens().filter(r) and "abc.def" not in r.getMessage() and "patient_id=PAT000001" in r.getMessage()


def test_bedside_device_pages_keep_working_without_a_staff_session(api):
    from fastapi.testclient import TestClient
    from app.main import app
    raw = TestClient(app)
    token = raw.post("/api/iot/simulator-token", json={"patient_id": "PAT000001"})
    if token.status_code == 403 or token.status_code == 404:
        pytest.skip("the patient simulator is off")
    t = next(v for k, v in token.json().items() if "token" in k)
    assert raw.get("/api/device/messages", params={"patient_id": "PAT000001", "iot_token": t}).status_code == 200
    assert raw.get("/api/device/messages", params={"patient_id": "PAT000002", "iot_token": t}).status_code in (401, 403)
    assert raw.get("/api/device/messages", params={"patient_id": "PAT000001", "iot_token": t[:-2] + "xx"}).status_code == 401


# ---------- reasoning upgrades: options, tiers, usage and readiness ----------
def test_routing_offers_every_workflow_even_when_no_rule_matches(api):
    d = api("coordinator", "POST", "/agents/C1/run?explain=false", {"text": "something odd happened overnight"}).json()
    assert d["output"]["data"]["workflow"] is None and d["reasoning"] is None
    assert {o["id"] for o in d["output"]["options"]} == {"DEVICE_FAILURE", "DEVICE_RECALL", "WEATHER_DISRUPTION", "MISSED_THERAPY", "EQUIPMENT_REQUEST"}


def test_gemini_ranks_service_options_and_usage_is_recorded(api, gemini, db):
    def fake(**kw):
        body = json.loads(kw["prompt"])
        first = body["eligible_options"][0]["id"]
        assert "Task: Compare replacement devices" in kw["system_instruction"] and "DEV001064" not in kw["prompt"]
        kw["on_usage"]({"input_tokens": 410, "output_tokens": 55, "thinking_tokens": 30})
        return json.dumps({**GOOD, "ranked_options": [{"option_id": first, "rationale": "Closest with a free slot."}]})
    before = db("SELECT count(*) n FROM cc_model_calls")[0]["n"]
    with patch.object(ai, "generate_structured", side_effect=fake):
        r = api("biomed", "POST", "/agents/M5/run", {"device_id": "DEV001064"}).json()
    assert r["status"] == "completed" and r["reasoning"]["status"] == "available"
    assert r["reasoning"]["ranked_options"][0]["option_id"] == r["output"]["options"][0]["id"]
    row = db("SELECT agent_id,status,tier,input_tokens,output_tokens,thinking_tokens FROM cc_model_calls ORDER BY call_id DESC LIMIT 1")[0]
    assert db("SELECT count(*) n FROM cc_model_calls")[0]["n"] == before + 1
    assert row == {"agent_id": "M5", "status": "ok", "tier": "standard", "input_tokens": 410, "output_tokens": 55, "thinking_tokens": 30}


def test_ai_usage_is_for_administrators_only(api):
    assert api("biomed", "GET", "/admin/ai-usage").status_code == 403
    d = api("admin", "GET", "/admin/ai-usage?days=7").json()
    assert {"decisions", "cache_hits", "fallback_rate", "total_tokens"} <= set(d["totals"]) and "standard" in d["models"]


def test_integration_readiness_reports_states_without_secrets(api):
    r = api(None, "GET", "/api/health/integrations")
    assert r.status_code == 200
    d = r.json()
    assert d["database"]["operational"] and not d["database"]["migrations_pending"]
    assert d["agents"] == {"total": 24, "hybrid": 17, "deterministic": 7} and d["orchestrator"]["workflows"] == 5
    assert d["gemini"]["state"] in ("not_configured", "configured_untested", "connected", "unavailable", "circuit_open")
    assert d["weather"]["provider"] == "disabled" and d["weather"]["check"] == "unavailable"  # tests never call Open-Meteo
    s = get_settings()  # setting names may appear (for example a missing GEMINI_API_KEY); secret values never do
    assert all(v not in r.text for v in (s.db_password, s.carecompass_session_secret, s.database_url) + ((s.gemini_api_key,) if s.gemini_api_key else ()))


def test_integration_readiness_refuses_callers_on_other_computers(api):
    from fastapi.testclient import TestClient
    assert TestClient(app, client=("203.0.113.9", 40000)).get("/api/health/integrations").status_code == 404


def test_integration_readiness_refuses_requests_through_the_proxy_or_a_tunnel(api):
    from fastapi.testclient import TestClient
    local = TestClient(app)
    for header in ({"x-forwarded-for": "198.51.100.7"}, {"cf-connecting-ip": "198.51.100.7"}, {"forwarded": "for=198.51.100.7"}):
        assert local.get("/api/health/integrations", headers=header).status_code == 404


def test_caller_address_trusts_forwarding_headers_only_from_this_computer():
    from starlette.requests import Request
    from app.main import caller_address

    def req(peer, headers):
        return Request({"type": "http", "client": (peer, 1), "headers": [(k.encode(), v.encode()) for k, v in headers.items()]})
    assert caller_address(req("127.0.0.1", {"x-forwarded-for": "198.51.100.7, 127.0.0.1"})) == "198.51.100.7"
    assert caller_address(req("127.0.0.1", {"cf-connecting-ip": "203.0.113.5", "x-forwarded-for": "10.0.0.1"})) == "203.0.113.5"
    assert caller_address(req("127.0.0.1", {})) == "127.0.0.1"
    assert caller_address(req("203.0.113.9", {"x-forwarded-for": "127.0.0.1"})) == "203.0.113.9"


# ---------- Sarah: coordinator for the care agents H1-H6 ----------
def _unrecovered_missed(db):
    return db("""SELECT s.patient_id,s.session_id FROM therapy_sessions s JOIN patients p USING (patient_id) WHERE p.hospital_id=%s AND s.session_status='Missed' AND p.discharge_status<>'Discharged'
        AND NOT EXISTS (SELECT 1 FROM cc_workflow_runs w WHERE w.workflow='MISSED_THERAPY' AND w.subject_id=s.session_id AND w.status IN ('running','awaiting_approval','completed'))
        ORDER BY s.scheduled_datetime_utc DESC LIMIT 1""", (H,))[0]


def test_sarah_plans_from_rules_and_respects_roles(api):
    p = api("coordinator", "POST", "/sarah/plan", {"text": "Full care review for PAT000123"}).json()
    assert p["route"]["method"] == "rules" and [a["id"] for a in p["agents"]] == ["H2", "H3", "H1", "H4", "H6", "H5"] and p["patient_id"] == "PAT000123"
    n = api("nurse", "POST", "/sarah/plan", {"text": "Find a nurse and check the risk"}).json()
    assert {a["id"]: a["permitted"] for a in n["agents"]} == {"H1": True, "H6": False}
    for who in ("biomed", "logistics", "admin", "vendor", "command"):
        assert api(who, "POST", "/sarah/plan", {"text": "risk"}).status_code == 403
    assert api(None, "POST", "/sarah/plan", {"text": "risk"}).status_code == 401
    assert api("coordinator", "POST", "/sarah/run", {"text": "x y", "agents": ["M1"]}).status_code == 422
    assert api("coordinator", "POST", "/sarah/run", {"text": "x y", "agents": ["H1"], "extra": 1}).status_code == 422


def test_sarah_runs_all_six_care_agents_with_evidence_audit_and_an_approval_path(api, db):
    s = _unrecovered_missed(db)
    r = api("coordinator", "POST", "/sarah/run", {"text": f"Full care review for {s['patient_id']}", "agents": ["H1", "H2", "H3", "H4", "H5", "H6"]})
    assert r.status_code == 200, r.text
    r = r.json()
    steps = {x["id"]: x for x in r["steps"]}
    assert list(steps) == ["H2", "H3", "H1", "H4", "H6", "H5"]
    for a, x in steps.items():
        assert x["status"] in ("completed", "degraded"), (a, x)
        assert x["summary"] and x["evidence"] and x["step_id"]
    assert steps["H4"]["reasoning"] is None and steps["H1"]["reasoning"]["status"] == "not_configured"  # rules-only agent; no Gemini in tests, and it says so
    assert any(h["to"] == ["H5"] for h in r["handoffs"]) and any(e["source"] in ("H1", "H6") for e in steps["H5"]["evidence"])
    rows_ = db("SELECT agent_id,title FROM cc_agent_steps WHERE step_id=ANY(%s)", ([x["step_id"] for x in steps.values()],))
    assert sorted(x["agent_id"] for x in rows_) == sorted(steps) and all(x["title"].startswith("Sarah: ") for x in rows_)
    assert db("SELECT count(*) n FROM audit_log WHERE action='SARAH_REQUEST' AND new_value::text LIKE %s", (f"%{r['request_id']}%",))[0]["n"] == 1
    assert db("SELECT count(*) n FROM audit_log WHERE action='AGENT_RUN' AND new_value::text LIKE %s", (f"%{r['request_id']}%",))[0]["n"] == 6
    ap = r["approval"]
    assert ap["workflow"] == "MISSED_THERAPY" and ap["session_id"] == s["session_id"] and ap["can_start"]
    d = begin(api, "coordinator", "MISSED_THERAPY", session_id=ap["session_id"])  # Sarah only offers it; the existing workflow and its gates take over
    assert d["status"] == "awaiting_approval"
    again = api("coordinator", "POST", "/sarah/run", {"text": "next", "patient_id": s["patient_id"], "agents": ["H2"]}).json()
    assert not again["approval"] or again["approval"]["session_id"] != s["session_id"]


def test_sarah_hands_the_patient_from_h2_to_the_patient_agents(api):
    r = api("coordinator", "POST", "/sarah/run", {"text": "Find a nurse for the patient with the most missed sessions", "agents": ["H6"]}).json()
    assert r["handoffs"][0]["from"] == "H2" and r["handoffs"][0]["to"] == ["H6"] and r["patient_id"]
    assert [x["id"] for x in r["steps"]] == ["H2", "H6"] and all(x["status"] in ("completed", "degraded") for x in r["steps"])


def test_sarah_reports_refusals_and_roles_honestly(api, db):
    other = db("SELECT patient_id FROM patients WHERE hospital_id=%s AND assigned_nurse_id<>'NUR00380' AND discharge_status<>'Discharged' LIMIT 1", (H,))[0]["patient_id"]
    r = api("nurse", "POST", "/sarah/run", {"text": f"Risk and a nurse for {other}", "agents": ["H1", "H6"]}).json()
    assert {x["id"]: x["status"] for x in r["steps"]} == {"H1": "refused", "H6": "not_permitted"} and r["approval"] is None
    assert all(x["message"] for x in r["steps"])


def test_sarah_asks_gemini_only_when_no_rule_matches(api, gemini):
    pick = {**GOOD, "ranked_options": [{"option_id": "H3", "rationale": "The request is about equipment at home."}]}
    with patch.object(ai, "generate_structured", return_value=json.dumps(pick)) as call:
        a = api("coordinator", "POST", "/sarah/plan", {"text": "Is the kit at home OK for Mrs Lopez?"}).json()
        b = api("coordinator", "POST", "/sarah/plan", {"text": "What is the risk for PAT000123?"}).json()
    assert a["route"]["method"] == "gemini" and [x["id"] for x in a["agents"]] == ["H3"] and call.call_count == 1
    assert b["route"]["method"] == "rules"


def test_sarah_without_gemini_says_it_cannot_interpret_unmatched_requests(api):
    r = api("coordinator", "POST", "/sarah/plan", {"text": "Is the kit at home OK for Mrs Lopez?"}).json()
    assert r["route"]["method"] == "none" and r["agents"] == [] and "not configured" in r["route"]["why"]


# ---------- Head Nurse oversight: every nurse and the patients under them ----------
def _away_nurse(db):
    """A nurse at another hospital whose active caseload has a missed session."""
    return db("""SELECT a.nurse_id,n.hospital_id FROM nurse_patient_assignment a JOIN nurses n USING (nurse_id) JOIN patients p USING (patient_id) JOIN therapy_sessions s USING (patient_id)
                 WHERE a.active_status AND n.hospital_id<>%s AND p.discharge_status<>'Discharged' AND s.session_status='Missed' AND s.scheduled_datetime_utc<NOW()
                 GROUP BY 1,2 ORDER BY count(*) DESC,1 LIMIT 1""", (H,))[0]


def test_head_nurse_oversees_every_nurse_and_their_patients_while_nurses_keep_their_own(api, db):
    away = db("SELECT patient_id FROM patients WHERE hospital_id<>%s AND discharge_status<>'Discharged' LIMIT 1", (H,))[0]["patient_id"]
    me = api("headnurse", "GET", "/me").json()
    assert me["scope"] == "nursing" and me["network"] and me["names"]
    p = api("headnurse", "GET", f"/patients/{away}")
    assert p.status_code == 200 and p.json()["patient"]["name"] != away  # names stay visible to the Head Nurse
    assert api("headnurse", "POST", "/agents/H1/run", {"patient_id": away}).status_code == 200
    assert api("coordinator", "GET", f"/patients/{away}").status_code == 404  # the coordinator keeps one hospital
    assert api("nurse", "GET", f"/patients/{away}").status_code == 404
    assert {p["assigned_nurse_id"] for p in api("nurse", "GET", "/patients").json()["rows"]} == {"NUR00380"}
    w = api("headnurse", "GET", "/workforce").json()
    assert len({r["hospital_id"] for r in w["rows"]}) > 1 and len(w["rows"]) == db("SELECT count(*) n FROM nurses")[0]["n"]
    assert all("missed_30d" in r and "done_30d" in r for r in w["rows"]) and w["hospitals"] and w["scope"] == "All hospitals"
    one_site = api("headnurse", "GET", "/workforce?hospital_id=HOSP0066").json()
    assert one_site["rows"] and {r["hospital_id"] for r in one_site["rows"]} == {"HOSP0066"}
    assert api("coordinator", "GET", "/workforce").status_code == api("nurse", "GET", "/workforce").status_code == 403  # workforce is the Head Nurse's screen
    home = api("headnurse", "GET", "/home").json()
    assert home["kpis"][0]["value"] == db("SELECT count(*) n FROM patients WHERE discharge_status<>'Discharged'")[0]["n"]


def test_h2_and_h3_review_one_nurses_caseload_within_scope(api, db):
    n = _away_nurse(db)
    r = api("headnurse", "POST", "/agents/H2/run", {"nurse_id": n["nurse_id"]})
    assert r.status_code == 200, r.text
    out = r.json()["output"]
    mine = {x["patient_id"] for x in db("SELECT patient_id FROM nurse_patient_assignment WHERE nurse_id=%s AND active_status", (n["nurse_id"],))}
    assert n["nurse_id"] in out["summary"] and out["options"] and {o["id"] for o in out["options"]} <= mine
    h3 = api("headnurse", "POST", "/agents/H3/run", {"nurse_id": n["nurse_id"]}).json()["output"]
    assert "caseload" in h3["summary"]
    wide = api("headnurse", "POST", "/agents/H2/run", {}).json()["output"]
    assert "across all hospitals" in wide["summary"] and any(f.startswith("Nurse ") for f in wide["findings"])
    assert api("nurse", "POST", "/agents/H2/run", {"nurse_id": n["nurse_id"]}).status_code == 404  # a nurse sees only their own caseload
    assert api("nurse", "POST", "/agents/H2/run", {"nurse_id": "NUR00380"}).status_code == 200
    assert api("coordinator", "POST", "/agents/H2/run", {"nurse_id": n["nurse_id"]}).status_code == 404  # outside the coordinator's hospital
    assert api("headnurse", "POST", "/agents/H1/run", {"patient_id": next(iter(mine)), "nurse_id": n["nurse_id"]}).status_code == 422
    nurse_view = api("nurse", "POST", "/agents/H2/run", {}).json()["output"]
    assert {o["id"] for o in nurse_view["options"]} <= {x["patient_id"] for x in db("SELECT patient_id FROM nurse_patient_assignment WHERE nurse_id='NUR00380' AND active_status")}


def test_sarah_lets_the_head_nurse_review_any_nurses_caseload(api, db):
    n = _away_nurse(db)
    plan = api("headnurse", "POST", "/sarah/plan", {"text": f"How is nurse {n['nurse_id']} doing with their patients' treatment?"}).json()
    assert plan["nurse_id"] == n["nurse_id"] and [a["id"] for a in plan["agents"]] == ["H2", "H3", "H1"]
    r = api("headnurse", "POST", "/sarah/run", {"text": f"Full care review for nurse {n['nurse_id']}", "agents": list("H1 H2 H3 H4 H5 H6".split())})
    assert r.status_code == 200, r.text
    r = r.json()
    mine = {x["patient_id"] for x in db("SELECT patient_id FROM nurse_patient_assignment WHERE nurse_id=%s AND active_status", (n["nurse_id"],))}
    assert r["nurse_id"] == n["nurse_id"] and r["patient_id"] in mine
    assert r["handoffs"][0]["from"] == "Sarah" and n["nurse_id"] in r["handoffs"][0]["what"] and r["handoffs"][1]["from"] == "H2"
    assert all(s["status"] in ("completed", "degraded") for s in r["steps"]), r["steps"]
    team = api("headnurse", "POST", "/sarah/plan", {"text": "Which nurses' patients missed the most sessions?"}).json()
    assert [a["id"] for a in team["agents"]][:1] == ["H2"] and "H6" not in [a["id"] for a in team["agents"]]
    assert [a["id"] for a in api("headnurse", "POST", "/sarah/plan", {"text": "Find a nurse for the patient with the most missed sessions"}).json()["agents"]] == ["H2", "H6"]
    denied = api("nurse", "POST", "/sarah/run", {"text": f"Review nurse {n['nurse_id']}", "agents": ["H2"]})
    assert denied.status_code == 404


# ---------- Sarah: patient id in, every care agent engaged, current status out ----------
def test_sarah_engages_every_care_agent_for_a_named_patient_and_reports_the_current_stage(api, db):
    pid = db("""SELECT p.patient_id FROM patients p JOIN therapy_episodes e USING (patient_id) WHERE p.hospital_id=%s AND p.discharge_status<>'Discharged' AND e.status='Active'
                ORDER BY p.patient_id LIMIT 1""", (H,))[0]["patient_id"]
    plan = api("headnurse", "POST", "/sarah/plan", {"text": pid}).json()
    assert [a["id"] for a in plan["agents"]] == ["H2", "H3", "H1", "H4", "H6", "H5"] and pid in plan["route"]["why"]
    r = api("headnurse", "POST", "/sarah/run", {"text": pid, "agents": [a["id"] for a in plan["agents"]]}).json()
    st = r["status"]
    assert st["patient_id"] == pid and st["stages"] == ["In care", "Care plan", "Therapy", "Recovery and follow-up", "Discharged"] and 1 <= st["at"] <= 5
    assert st["label"] and st["detail"] and st["tone"] and st["next_action"] and "rules" in st["basis"]
    facts = {f["label"]: f["value"] for f in st["facts"]}
    assert {"Care status", "Nurse", "Care plan", "Sessions", "Risk priority", "Eligibility", "Home devices"} <= set(facts)
    done = db("SELECT count(*) n FROM therapy_sessions WHERE patient_id=%s AND session_status='Completed'", (pid,))[0]["n"]
    assert facts["Sessions"].startswith(f"{done} completed")
    assert st["links"][0] == {"label": "Open patient record", "screens": ["patients", "care-plans"], "params": {"patient": pid}}
    for link in st["links"][1:]:
        assert api("headnurse", "GET", f"/workflows/{link['params']['run']}").status_code == 200
    gone = db("SELECT patient_id FROM patients WHERE hospital_id=%s AND discharge_status='Discharged' LIMIT 1", (H,))[0]["patient_id"]
    g = api("coordinator", "POST", "/sarah/run", {"text": gone, "agents": ["H2", "H3", "H1", "H4", "H6", "H5"]}).json()
    assert g["status"]["at"] == 5 and g["status"]["label"] == "Discharged"
    away = db("SELECT patient_id FROM patients WHERE hospital_id<>%s LIMIT 1", (H,))[0]["patient_id"]
    assert api("coordinator", "POST", "/sarah/run", {"text": away, "agents": ["H1", "H2"]}).json()["status"] is None  # refused agents give no status


def test_sarah_streams_each_agent_as_it_is_engaged(api, db):
    pid = db("SELECT patient_id FROM patients WHERE assigned_nurse_id='NUR00380' AND discharge_status<>'Discharged' ORDER BY patient_id LIMIT 1")[0]["patient_id"]
    r = api("nurse", "POST", "/sarah/run/stream", {"text": f"Status of {pid}", "agents": ["H1", "H2", "H3", "H4", "H5", "H6"]})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(x) for x in r.text.splitlines() if x]
    assert events[-1]["event"] == "result" and events[-1]["data"]["status"]["patient_id"] == pid
    seen = [(e["id"], e["status"]) for e in events if e["event"] == "step"]
    assert ("H6", "not_permitted") in seen  # the nurse role does not use H6, and Sarah says so first
    for a in ("H2", "H3", "H1", "H4", "H5"):
        mine = [s for i, s in seen if i == a]
        assert mine[0] == "running" and mine[-1] in ("checked", "degraded", "completed", "reasoning"), (a, mine)
    order = [i for i, s in seen if s == "running"]
    assert order == ["H2", "H3", "H1", "H4", "H5"]
    assert api("biomed", "POST", "/sarah/run/stream", {"text": pid, "agents": ["H1"]}).status_code == 403
    assert api("nurse", "POST", "/sarah/run/stream", {"text": "x y", "agents": ["M1"]}).status_code == 422


def test_sarah_status_wording_engages_every_agent_and_hands_over_a_patient(api):
    plan = api("coordinator", "POST", "/sarah/plan", {"text": "Current status of the patient with the most missed sessions"}).json()
    assert [a["id"] for a in plan["agents"]] == ["H2", "H3", "H1", "H4", "H6", "H5"]
    r = api("coordinator", "POST", "/sarah/run", {"text": "Current status of the patient with the most missed sessions", "agents": [a["id"] for a in plan["agents"]]}).json()
    assert r["handoffs"][0]["from"] == "H2" and r["status"]["patient_id"] == r["patient_id"]
