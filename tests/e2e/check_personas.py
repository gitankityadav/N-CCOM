"""Sign-in, landing page, permissions and sign-out for every persona, in a real browser against the real API.

    python tests/e2e/check_personas.py        (E2E_WEB, E2E_CHROME as for run_e2e.py)

For each account it signs in through the sign-in page, checks the dashboard that opens, compares the screens the
server grants with shared/access-policy.json, tries one screen, one agent, one workflow and the administrator
console that the role is NOT allowed, then signs out and confirms the old session token no longer works.
Changes no records.
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(__file__))
from run_e2e import ACC, PAGE_API, ROOT, User, WEB  # noqa: E402

POLICY = json.loads((ROOT / "shared/access-policy.json").read_text(encoding="utf-8"))
ROLE = {"coordinator": "Patient Care Coordinator", "nurse": "Nurse", "command": "Healthcare Command Lead", "biomed": "Biomedical Engineer Manager",
        "vendor": "Vendor Service Manager", "logistics": "Logistics Manager", "headnurse": "Head Nurse", "admin": "Administrator"}
FETCH = "([a,p,m,b])=>fetch(a+p,{method:m,headers:{'Content-Type':'application/json',Authorization:'Bearer '+localStorage.getItem('cc-token')},body:b}).then(r=>r.status)"


def check(b, who):
    role, problems, notes = ROLE[who], [], []
    u = User(b, who)  # signs in through the form
    home = POLICY["personas"][role]["home"]
    u.p.wait_for_timeout(800)
    landed = u.p.evaluate("()=>({hash:location.hash,h:document.querySelector('main h1')?.innerText||''})")
    # Sign-in opens the role's home screen without changing the address; compare with that screen opened directly.
    u.open(home)
    expected = u.p.evaluate("()=>document.querySelector('main h1')?.innerText||''")
    if not landed["h"] or landed["h"] != expected or landed["hash"] not in ("", "#/", f"#/{home}"):
        problems.append(f"landed on {landed}, expected the {home} screen ({expected!r})")
    notes.append(f"landed on {home} ({landed['h'][:40]!r})")
    me = u.api("/me")
    if me.get("role") != role:
        problems.append(f"/me role {me.get('role')}")
    granted, policy = set(me.get("screens", [])), set(POLICY["screens"][role])
    if granted != policy:
        problems.append(f"screens differ from policy: extra {sorted(granted - policy)}, missing {sorted(policy - granted)}")
    notes.append(f"{len(granted)} screens as in policy")
    # A screen of another role: the app must not show it.
    other = sorted({s for ids in POLICY["screens"].values() for s in ids} - policy)
    if other:
        u.open(other[0])
        after = u.p.evaluate("()=>({hash:location.hash,text:document.querySelector('main')?.innerText.slice(0,200)||''})")
        if "does not include that screen" not in after["text"]:
            problems.append(f"forbidden screen {other[0]} rendered: {after}")
        notes.append(f"screen {other[0]} refused")
    # API refusals.
    agent = next((a for a in sorted({x for v in POLICY["agents"].values() for x in v}) if a not in POLICY["agents"][role]), None)
    if agent:
        code = u.p.evaluate(FETCH, [PAGE_API, f"/api/command/agents/{agent}/run", "POST", "{}"])
        (notes if code == 403 else problems).append(f"agent {agent} -> {code}")
    flow = next((w for w, roles in POLICY["workflow_start"].items() if role not in roles), None)
    if flow:
        code = u.p.evaluate(FETCH, [PAGE_API, f"/api/command/workflows/{flow}/start", "POST", "{}"])
        (notes if code == 403 else problems).append(f"start {flow} -> {code}")
    if role != "Administrator":
        code = u.p.evaluate(FETCH, [PAGE_API, "/api/command/admin/security", "GET", None])
        (notes if code == 403 else problems).append(f"admin console -> {code}")
    # Sign out.
    token = u.p.evaluate("localStorage.getItem('cc-token')")
    u.open(home)
    u.btn("Your account").click()
    u.btn("Sign out").click()
    u.p.wait_for_selector(".signin", timeout=15000)
    code = u.p.evaluate("([a,t])=>fetch(a+'/api/command/me',{headers:{Authorization:'Bearer '+t}}).then(r=>r.status)", [PAGE_API, token])
    (notes if code == 401 else problems).append(f"signed out; old token -> {code}")
    u.ctx.close()
    return problems, notes


if __name__ == "__main__":
    failed = 0
    with sync_playwright() as pw:
        exe = os.environ.get("E2E_CHROME")
        browser = pw.chromium.launch(**({"executable_path": exe} if exe else {}))
        print(f"Website: {WEB}")
        for who in ["coordinator", "nurse", "command", "biomed", "vendor", "logistics", "headnurse", "admin"]:
            try:
                problems, notes = check(browser, who)
            except Exception as exc:  # noqa: BLE001
                problems, notes = [str(exc).splitlines()[0][:300]], []
            failed += bool(problems)
            print(f"{'PASS' if not problems else 'FAIL'} {ROLE[who]} ({ACC[who][1]}): {'; '.join(problems or notes)}", flush=True)
        browser.close()
    print(f"\n{8 - failed} of 8 accounts passed.")
    sys.exit(1 if failed else 0)
