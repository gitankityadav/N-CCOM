"""Run every rules + Gemini agent once through the real HTTP API and report, per agent, whether Gemini really answered.

    python tests/e2e/run_agents_live.py [--api http://127.0.0.1:8000]

Each agent runs as a role the access policy allows, on records that role may see. On-demand runs change no records:
they add a step, an audit entry and a model-usage row. "live" means Gemini returned an answer that passed the schema
and evidence checks; "cache" means an identical earlier answer was reused; anything else is the rule-based fallback.
Patient details are never printed.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_scenarios as rs  # noqa: E402  (sign-in helpers and accounts)

POLICY = json.loads((rs.ROOT / "shared/access-policy.json").read_text(encoding="utf-8"))
ROLE_KEY = rs.ROLES


def who_for(agent_id, prefer=("coordinator", "biomed", "command", "logistics", "headnurse", "vendor", "nurse", "admin")):
    allowed = {ROLE_KEY[r] for r, ids in POLICY["agents"].items() if agent_id in ids}
    return next(w for w in prefer if w in allowed)


def first(who, path, key, need=lambda r: True):
    status, data = rs.http("GET", path, who=who)
    rows = (data or {}).get("rows", []) if status == 200 else []
    return next((r[key] for r in rows if r.get(key) and need(r)), None)


def main():
    for who, (login, password, _) in rs.ACCOUNTS.items():
        status, data = rs.http("POST", "/api/auth/login", {"login": login, "password": password})
        if status != 200:
            sys.exit(f"Sign-in failed for {who}: {status}")
        rs.TOKENS[who] = data["access_token"]
    agents = rs.ok("GET", "/agents", who="admin")
    print(f"Gemini state reported by the API: {agents['ai'].get('state')} ({agents['ai'].get('model')})\n")
    hybrid = [a for a in agents["rows"] if a["reasoning"]]
    patient = first("coordinator", "/patients", "patient_id")
    device = first("biomed", "/devices", "device_id")
    run = first("command", "/workflows", "run_id")
    inputs = {"C1": {"text": "Infusion pump in ICU stopped and the patient's dialysis session is overdue"},
              "H1": {"patient_id": patient}, "H5": {"patient_id": patient}, "H6": {"patient_id": patient}, "H2": {}, "H3": {},
              "M5": {"device_id": device}, "S5": {"run_id": run}}
    tally = {"live": 0, "cache": 0, "fallback": 0, "error": 0}
    for a in hybrid:
        who = who_for(a["id"])
        body = {k: v for k, v in inputs.get(a["id"], {}).items() if v}
        t = time.time()
        status, data = rs.http("POST", f"/agents/{a['id']}/run", body, who=who, timeout=150)
        ms = round((time.time() - t) * 1000)
        if status != 200:
            tally["error"] += 1
            print(f"{a['id']:3} {a['tier']:8} ERROR {status} as {who}: {str((data or {}).get('detail'))[:90]}")
            continue
        r = data.get("reasoning") or {}
        kind = "cache" if r.get("cached") else "live" if r.get("status") == "available" else "fallback"
        tally[kind] += 1
        ranked = len(r.get("ranked_options") or [])
        detail = (f"model {r.get('model')}, tokens in/out/thinking {r.get('input_tokens')}/{r.get('output_tokens')}/{r.get('thinking_tokens')}, "
                  f"{len(r.get("key_factors") or [])} evidence-cited factors, confidence {r.get("confidence")}, {ranked} options ranked of {len(data['output'].get('options') or [])}"
                  if kind != "fallback" else f"{r.get('status') or 'no reasoning'} {r.get('error_code') or ''} {r.get('message') or ''}".strip())
        print(f"{a['id']:3} {a['tier']:8} {kind.upper():8} {ms:6} ms as {who:11} {detail}")
    print(f"\n{len(hybrid)} hybrid agents: {tally['live']} live Gemini, {tally['cache']} reused from cache, {tally['fallback']} rule-based fallback, {tally['error']} errors")
    sys.exit(1 if tally["error"] else 0)


if __name__ == "__main__":
    main()
