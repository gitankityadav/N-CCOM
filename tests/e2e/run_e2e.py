"""Browser tests for every persona, using the real frontend, API and database.

    pip install playwright && playwright install chromium
    npm run local
    python tests/e2e/run_e2e.py [screens|flows|mobile] [reset] [--shots DIR]

Reads the demonstration accounts from .local/auth/DEMO_PASSWORDS.md (written by the first npm run local). The flows change records in the local database.
"reset" also resets the vendor's password, after which the documented one stops working. Use it on a throwaway copy.
"""
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
WEB, API = os.environ.get("E2E_WEB", "http://127.0.0.1:5173"), os.environ.get("E2E_API", "http://127.0.0.1:8000")
# The address the page itself uses for the API: the website's own origin, which forwards /api (the CSP allows only that).
PAGE_API = os.environ.get("E2E_PAGE_API", WEB)
KEYS = {"Patient Care Coordinator": "coordinator", "Nurse": "nurse", "Healthcare Command Lead": "command", "Biomedical Engineer Manager": "biomed",
        "Vendor Service Manager": "vendor", "Logistics Manager": "logistics", "Administrator": "admin", "Head Nurse": "headnurse"}
ACC = {}
for line in (ROOT / ".local/auth/DEMO_PASSWORDS.md").read_text(encoding="utf-8").splitlines():
    m = re.match(r"\| [^|]+ \| `([^`]+)` \| `([^`]+)` \| `([^`]+)` \| ([^|]+) \|", line)
    if m:
        ACC[KEYS[m[4].strip()]] = (m[1], m[2], m[3])
SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1]) if "--shots" in sys.argv else None
results: list[tuple[str, bool, str]] = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  {detail}" if detail else ""), flush=True)


class User:
    def __init__(self, browser, who, size=(1440, 900)):
        self.who, self.errors = who, []
        self.ctx = browser.new_context(viewport={"width": size[0], "height": size[1]}, accept_downloads=True)
        self.p = p = self.ctx.new_page()
        p.on("console", lambda m: self.errors.append(m.text) if m.type in ("error", "warning") and "openstreetmap" not in m.text and "ERR_" not in m.text else None)
        p.on("pageerror", lambda e: self.errors.append(f"page error: {e}"))
        p.on("response", lambda r: self.errors.append(f"{r.status} {r.request.method} {r.url}") if r.status >= 400 and (r.url.startswith(API) or r.url.startswith(PAGE_API + "/api")) else None)
        p.goto(WEB)
        p.get_by_label("User name or email").fill(ACC[who][1])
        p.get_by_label("Password", exact=True).fill(ACC[who][2])
        p.get_by_role("button", name="Sign in").click()
        p.wait_for_selector(".cc .menu", state="attached", timeout=20000)

    def api(self, path):
        return self.p.evaluate("([u,a])=>fetch(a+'/api/command'+u,{headers:{Authorization:'Bearer '+localStorage.getItem('cc-token')}}).then(r=>r.json())", [path, PAGE_API])

    def until(self, expression, seconds=20):
        """Poll without eval, so the site's content security policy stays switched on during the tests."""
        for _ in range(seconds * 10):
            if self.p.evaluate(expression):
                return
            self.p.wait_for_timeout(100)
        raise AssertionError(f"timed out waiting for {expression}")

    def open(self, screen, **params):
        q = "&".join(f"{k}={v}" for k, v in params.items())
        self.p.evaluate("h=>{location.hash=h}", f"#/{screen}" + (f"?{q}" if q else ""))
        self.p.wait_for_timeout(350)
        self.until("!document.querySelector('main .loading')")

    def btn(self, name, scope=None, exact=False):
        return (scope or self.p).get_by_role("button", name=name, exact=exact).first

    def field(self, label, scope=None):
        return (scope or self.p).locator(f'.field:has(> span:text-is("{label}")) :is(input,select,textarea)').first

    def shot(self, name):
        if SHOTS:
            SHOTS.mkdir(parents=True, exist_ok=True)
            self.p.screenshot(path=str(SHOTS / f"{name}.png"))

    def run_id(self):
        self.until("location.hash.includes('run=RUN')")
        return re.search(r"run=(RUN-[A-Z0-9-]+)", self.p.url)[1]

    def wait_status(self, run, *status, timeout=40):
        for _ in range(timeout * 2):
            d = self.api(f"/workflows/{run}")
            if d["status"] in status:
                self.p.wait_for_timeout(1800)
                return d
            self.p.wait_for_timeout(500)
        raise AssertionError(f"{run} is {d['status']} ({d.get('error')}), expected {status}")

    def approve(self, run, select=None):
        self.open("workflows", run=run)
        card = self.p.locator(".decide")
        expect(card).to_be_visible(timeout=15000)
        for box in card.locator("input[type=checkbox]").all():
            box.check()
        if select:
            select(card)
        self.shot(f"decision-{self.who}-{run[-4:]}")
        self.btn("Approve", card, exact=True).click()
        expect(self.p.locator(".toast")).to_contain_text("Approved")


def screens(b, size=(1440, 900), tag=""):
    for who in ACC:
        u = User(b, who, size)
        ids, bad = u.api("/me")["screens"], []
        for s in ids:
            u.errors.clear()
            try:
                u.open(s)
                u.p.wait_for_timeout(200)
                info = u.p.evaluate("()=>{const m=document.querySelector('main');return {h:m.querySelector('h1')?.innerText,over:m.scrollWidth-m.clientWidth,alert:[...m.querySelectorAll('[role=alert]')].map(x=>x.innerText),odd:m.innerText.match(/undefined|NaN|\\[object|Invalid Date/g)}}")
                if not info["h"] or info["over"] > 1 or info["alert"] or info["odd"] or u.errors:
                    bad.append(f"{s}: {info} {u.errors[:2]}")
            except Exception as exc:  # noqa: BLE001
                bad.append(f"{s}: {str(exc)[:120]}")
            u.shot(f"{tag}{who}-{s}")
        record(f"{tag}{who}: {len(ids)} screens render without errors", not bad, "; ".join(bad))
        u.ctx.close()


def flow(name):
    def wrap(fn):
        def run(us):
            try:
                record(name, True, fn(us) or "")
            except Exception as exc:  # noqa: BLE001
                record(name, False, (str(exc).splitlines() or [''])[0][:300] or repr(exc))
                for u in us.values():
                    u.shot(f"failed-{fn.__name__}-{u.who}")
                    u.p.keyboard.press("Escape")
        run.__name__ = fn.__name__
        return run
    return wrap


@flow("Device failure: nurse reports, Biomedical approves, nurse confirms, vendor services, Biomedical closes")
def device_failure(us):
    n, bio, v = us["nurse"], us["biomed"], us["vendor"]
    rows = n.api("/devices")["rows"]
    dev = next(d["device_id"] for d in rows if d["mine"] and not d["open_ticket_id"] and not d["recall_case_id"])
    n.open("my-shift")
    n.btn("Report a device failure").click()
    n.field("Device").select_option(dev)
    n.field("Severity").select_option("Critical")
    n.btn("Start", n.p.locator(".modal"), exact=True).click()
    run = n.run_id()
    d = n.wait_status(run, "awaiting_approval")
    assert any("Waiting for" in x for x in n.p.locator(".decide .notice").all_inner_texts()), "the nurse must not be able to approve the plan"
    bio.approve(run)
    d = bio.wait_status(run, "awaiting_approval", "completed")
    if d["status"] != "completed":
        n.approve(run)
        d = n.wait_status(run, "completed")
    n.shot("run-completed")
    t = next(t for t in bio.api("/work-orders")["rows"] if t["device_id"] == dev and t["stage"] != "Closed")["ticket_id"]
    work_order(bio, v, t)
    return f"{run}, {t} closed"


def work_order(bio, v, ticket):
    def card(u):
        u.open("audit"), u.open("work-orders")
        t = next(x for x in u.api("/work-orders")["rows"] if x["ticket_id"] == ticket)
        u.p.locator(".kcard", has_text=t["device_id"]).first.click()
        expect(u.p.locator(".modal h2").first).to_have_text(ticket)
        return t["stage"]
    if card(bio) == "Proposed":
        bio.btn("Accept work order").click()
        expect(bio.p.locator(".toast")).to_contain_text("Accepted")
    bio.p.keyboard.press("Escape")
    if card(v) in ("Open",):
        v.btn("Schedule", v.p.locator(".modal"), exact=True).click()
        expect(v.p.locator(".toast")).to_contain_text("scheduled")
    v.btn("Technician is on site").click()
    for i in range(4):
        v.btn("Record", v.p.locator(".modal"), exact=True).click()
        v.p.wait_for_timeout(700)
    expect(v.p.locator(".modal")).to_contain_text("Waiting for the hospital biomedical manager to verify")
    v.p.keyboard.press("Escape")
    card(bio)
    bio.btn("Verify and close").click()
    expect(bio.p.locator(".toast")).to_contain_text("Closed")
    bio.p.keyboard.press("Escape")


@flow("Device recall: vendor starts, Biomedical approves, nurse confirms, device is quarantined")
def recall(us):
    v, bio, n = us["vendor"], us["biomed"], us["nurse"]
    mine = {d["device_id"] for d in n.api("/devices")["rows"] if d["mine"]}
    rc = next(r for r in bio.api("/recalls")["rows"] if r["status"] == "Open" and r["with_patient"] and r["device_id"] in mine)
    v.open("missions")
    v.btn("Respond to a recall").click()
    v.field("Recall").select_option(rc["recall_case_id"])
    v.btn("Start", v.p.locator(".modal"), exact=True).click()
    run = v.run_id()
    v.wait_status(run, "awaiting_approval")
    bio.approve(run)
    if bio.wait_status(run, "awaiting_approval", "completed")["status"] != "completed":
        n.approve(run)
        n.wait_status(run, "completed")
    d = next(x for x in bio.api("/devices")["rows"] if x["device_id"] == rc["device_id"])
    assert d["zone"] == "QUARANTINE" and not d["with_patient"], d["zone"]
    return f"{run}, {rc['device_id']} in quarantine"


@flow("Weather disruption: Logistics approves shipments, the coordinator approves visits")
def weather(us):
    lo, co = us["logistics"], us["coordinator"]
    lo.open("supply")
    lo.btn("Respond to weather").click()
    lo.field("Hospital").select_option("HOSP0034")
    lo.field("Weather source").select_option("storm")
    lo.btn("Start", lo.p.locator(".modal"), exact=True).click()
    run = lo.run_id()
    lo.wait_status(run, "awaiting_approval")
    lo.approve(run)
    lo.wait_status(run, "awaiting_approval")
    co.approve(run)
    d = co.wait_status(run, "completed")
    return f"{run}: {' '.join(d['result']['outcomes'])}"


@flow("Missed therapy: the coordinator plans with another nurse, the Head Nurse approves the change")
def missed(us):
    co, hn = us["coordinator"], us["headnurse"]
    co.open("coordination")
    co.btn("Recover", co.p.locator(".needs"), exact=True).click()
    co.btn("Start", co.p.locator(".modal"), exact=True).click()
    run = co.run_id()
    co.wait_status(run, "awaiting_approval")

    def other(card):
        s = co.field("Nurse", card)
        opts = s.locator("option").all()
        s.select_option(next(o.get_attribute("value") for o in opts if "current nurse" not in o.inner_text()))
    co.approve(run, other)
    co.wait_status(run, "awaiting_approval")
    hn.approve(run)
    hn.wait_status(run, "completed")
    return run


@flow("Equipment request: the nurse asks, the Head Nurse allocates, the nurse confirms")
def equipment(us):
    n, hn = us["nurse"], us["headnurse"]
    n.open("my-shift")
    n.btn("Request equipment").click()
    n.p.wait_for_timeout(600)
    n.field("Equipment").select_option("Defibrillator")
    pats = [o.get_attribute("value") for o in n.field("Patient").locator("option").all()]
    used = {p["patient_id"] for p in n.api("/handover")["patients"] if p["device"]}
    n.field("Patient").select_option(next(p for p in pats if p not in used))
    n.btn("Start", n.p.locator(".modal"), exact=True).click()
    run = n.run_id()
    n.wait_status(run, "awaiting_approval")
    hn.approve(run)
    hn.wait_status(run, "awaiting_approval")
    n.approve(run)
    n.wait_status(run, "completed")
    return run


@flow("Rejection: a reason is required and nothing changes")
def reject(us):
    bio, hn = us["biomed"], us["headnurse"]
    hn.open("command-center")
    dev = next(d["device_id"] for d in hn.api("/devices")["rows"] if not d["with_patient"] and not d["open_ticket_id"] and not d["recall_case_id"])
    hn.btn("Report a device failure").click()
    hn.field("Device").select_option(dev)
    hn.btn("Start", hn.p.locator(".modal"), exact=True).click()
    run = hn.run_id()
    hn.wait_status(run, "awaiting_approval")
    bio.open("workflows", run=run)
    expect(bio.btn("Reject", exact=True)).to_be_disabled()
    bio.field("Note").fill("Not needed today")
    bio.btn("Reject", exact=True).click()
    bio.wait_status(run, "rejected")
    assert not next(d for d in bio.api("/devices")["rows"] if d["device_id"] == dev)["open_ticket_id"]
    return run


@flow("Procurement: check stock, approve the need, approve the order, confirm receipt")
def procurement(us):
    lo = us["logistics"]
    lo.open("procurement")
    lo.btn("Check stock").click()
    expect(lo.p.locator(".toast")).to_be_visible()
    lo.p.wait_for_timeout(800)
    lo.p.locator(".kanban section").nth(0).locator(".kcard").first.click()
    for b, t in (("Approve need", "Need approved"), ("Approve order", "Order approved"), ("Confirm receipt", "Received")):
        lo.btn(b).click()
        expect(lo.p.locator(".toast")).to_contain_text(t)
        lo.p.wait_for_timeout(400)
    lo.p.keyboard.press("Escape")


@flow("Gap radar: one-tap level starts a workflow directly, and stop returns every gap to suggest")
def gaps(us):
    bio = us["biomed"]
    bio.open("device-gaps")
    bio.p.locator(".list button", has_text="Maintenance overdue with no ticket").click()
    assert bio.p.get_by_role("button", name="One tap", exact=True).count() == 0, "a gap without a workflow must not offer one tap"
    bio.p.locator(".list button", has_text="Device down with no service ticket").click()
    bio.btn("One tap", exact=True).click()
    bio.p.wait_for_timeout(900)
    bio.btn("Start now").click()
    run = bio.run_id()
    d = bio.wait_status(run, "awaiting_approval")
    bio.p.evaluate("([a,id])=>fetch(a+'/api/command/approvals/'+id+'/decide',{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+localStorage.getItem('cc-token')},body:JSON.stringify({approve:false,note:'End of test'})})", [PAGE_API, d["approvals"][0]["approval_id"]])
    bio.open("device-gaps")
    bio.btn("Stop all one-tap starts").click()
    expect(bio.p.locator(".toast")).to_contain_text("suggest only")
    assert all(g["level"] == "suggest" for g in bio.api("/gaps/device")["rows"])
    return run


@flow("Visits, handover, care plan and session records")
def care(us):
    co, n, hn = us["coordinator"], us["nurse"], us["headnurse"]
    co.open("visits")
    co.p.get_by_label("Weather source").select_option("ice")
    co.p.wait_for_timeout(800)
    co.btn("Remote", exact=True).click()
    expect(co.p.locator(".toast")).to_contain_text("remote")
    co.btn("Match", exact=True).click()
    expect(co.p.locator(".modal table").first).to_be_visible()
    co.p.keyboard.press("Escape")
    co.open("care-plans")
    co.p.locator("tbody tr").first.click()
    co.btn("Book", co.p.locator(".modal"), exact=True).click()
    expect(co.p.locator(".toast")).to_contain_text("booked")
    co.p.keyboard.press("Escape")
    n.open("handover")
    n.field("Note").fill("Browser test note: check pump battery.")
    n.btn("Add note").click()
    expect(n.p.locator(".toast")).to_contain_text("Note added")
    hn.open("handover")
    hn.btn("Acknowledge").click()
    expect(hn.p.locator(".toast")).to_contain_text("Acknowledged")


@flow("Preventive maintenance: move a device, then book its maintenance")
def maintenance(us):
    bio = us["biomed"]
    d = next(x for x in bio.api("/devices")["rows"] if not x["with_patient"] and not x["open_ticket_id"] and not x["recall_case_id"] and x["zone"] != "PORTER")
    bio.open("asset-health")
    bio.p.get_by_label("Find a device").fill(d["device_id"])
    bio.p.locator("tbody tr", has_text=d["device_id"]).first.click()
    bio.btn("Record move").click()
    expect(bio.p.locator(".toast")).to_contain_text("Porter hub")
    bio.btn("Book maintenance").click()
    expect(bio.p.locator(".toast")).to_contain_text("raised")
    after = next(x for x in bio.api("/devices")["rows"] if x["device_id"] == d["device_id"])
    assert after["open_ticket_id"] and after["zone"] == "WORKSHOP", after["zone"]
    return f"{d['device_id']}, {after['open_ticket_id']}"


@flow("Remaining record actions: keep and move a visit, shipment status, decline a requisition, complete a case")
def record_actions(us):
    co, lo = us["coordinator"], us["logistics"]
    co.open("visits")
    for name, text, value in (("Keep", "kept", "keep"), ("Move 24 h", "24 hours", "defer")):
        row = co.p.locator("tbody tr").filter(has=co.p.get_by_role("button", name=name, exact=True)).first
        pid = re.search(r"PAT\d{6}", row.inner_text())[0]
        co.btn(name, row, exact=True).click()
        expect(co.p.locator(".toast")).to_contain_text(text)
        assert any(v["patient_id"] == pid and v["decision"] == value for v in co.api("/visits")["rows"]), f"{name} was not saved"
        co.p.wait_for_timeout(500)
    pid = next(p["patient_id"] for p in co.api("/patients")["rows"] if p["cases"])
    before = next(p["cases"] for p in co.api("/patients")["rows"] if p["patient_id"] == pid)
    co.open("care-plans")
    co.p.get_by_label("Name, id or condition").fill(pid)
    co.p.locator("tbody tr", has_text=pid).first.click()
    co.btn("Complete", co.p.locator(".modal"), exact=True).click()
    expect(co.p.locator(".toast")).to_contain_text("Case completed")
    assert next(p["cases"] for p in co.api("/patients")["rows"] if p["patient_id"] == pid) == before - 1
    co.p.keyboard.press("Escape")
    ship, state = next((s["shipment_id"], s["shipment_status"]) for s in lo.api("/shipments")["rows"])
    lo.open("shipments")
    lo.p.locator("tbody tr", has_text=ship).first.click()
    if state == "In Transit":
        lo.btn("Mark delayed").click()
        expect(lo.p.locator(".toast")).to_contain_text("delayed")
    lo.btn("Mark in transit").click()
    expect(lo.p.locator(".toast")).to_contain_text("in transit")
    lo.btn("Mark delivered").click()
    expect(lo.p.locator(".toast")).to_contain_text("delivered")
    assert lo.api(f"/shipments/{ship}")["shipment"]["shipment_status"] == "Delivered"
    lo.p.keyboard.press("Escape")
    req = next(r for r in lo.api("/procurement")["rows"] if r["status"] == "need_approval")
    lo.open("procurement")
    lo.p.locator(".kanban section").nth(0).locator(".kcard", has_text=req["item_name"]).first.click()
    shown = re.search(r"REQ-[A-Z0-9-]+", lo.p.locator(".modal header").inner_text())[0]
    lo.btn("Decline", lo.p.locator(".modal"), exact=True).click()
    expect(lo.p.locator(".toast")).to_contain_text("Declined")
    assert next(r for r in lo.api("/procurement")["rows"] if r["requisition_id"] == shown)["status"] == "declined"
    lo.p.keyboard.press("Escape")
    return f"{ship}, {shown}, {pid}"


@flow("Password reset: the new password works, the old one does not")
def password_reset(us):
    a = us["admin"]
    user, email, old = ACC["vendor"]
    a.open("users")
    a.btn("Reset password", a.p.locator("tr", has_text="Daniel Brooks")).click()
    new = a.p.locator(".modal code").inner_text()
    a.btn("Close", a.p.locator(".modal footer"), exact=True).click()
    sign = "([u,l,p])=>fetch(u+'/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({login:l,password:p})}).then(r=>r.status)"
    ok, refused = a.p.evaluate(sign, [PAGE_API, email, new]), a.p.evaluate(sign, [PAGE_API, email, old])
    a.errors.clear()  # the refused sign-in is expected
    assert (ok, refused) == (200, 401), (ok, refused)
    ACC["vendor"] = (user, email, new)  # later sign-ins in this run


@flow("Agents: ask a question, run an agent, open the swarm, scan a device")
def agents(us):
    bio, n = us["biomed"], us["nurse"]
    bio.open("ask")
    bio.btn("Are any recalls open?").click()
    expect(bio.p.locator(".msg:not(.me) .pre").first).to_be_visible(timeout=30000)
    bio.open("atlas", agent="M2")
    bio.btn("Run agent").click()
    expect(bio.p.locator(".agent .lead")).to_be_visible(timeout=30000)
    bio.shot("agent-panel")
    bio.p.keyboard.press("Escape")
    bio.open("swarm")
    assert bio.p.locator(".swarm path").count() > 0
    bio.shot("swarm-active")
    bio.btn("Replay").click()
    n.open("ar")
    n.btn("Scan this device").click()
    expect(n.p.locator(".hud")).to_be_visible()


@flow("Copilot and Sarah: icons follow the role, Copilot answers, Sarah engages all six care agents, shows the patient's stage and opens the record")
def assistants(us):
    pc, bio, admin = us["coordinator"], us["biomed"], us["admin"]
    icons = lambda u: [x.get_attribute("aria-label") for x in u.p.locator(".assist .launch").all()]
    assert icons(pc) == ["Open Copilot", "Open Sarah"] and icons(bio) == ["Open Copilot"] and icons(admin) == [], (icons(pc), icons(bio), icons(admin))
    bio.btn("Open Copilot", exact=True).click()
    bio.p.locator("#copilot-panel .list.try button").first.click()
    expect(bio.p.locator("#copilot-panel .msg:not(.me) .pre").first).to_be_visible(timeout=60000)
    bio.btn("Close Copilot", exact=True).click()
    pc.btn("Open Sarah", exact=True).click()
    pc.p.locator("#sarah-panel .list.try button", has_text="Current status").click()
    expect(pc.p.locator("#sarah-panel .engage")).to_be_visible(timeout=30000)  # agents appear while they are engaged
    expect(pc.p.locator("#sarah-panel .pstatus")).to_be_visible(timeout=120000)
    states = pc.p.locator("#sarah-panel .sstep > details > summary .badge").all_inner_texts()
    assert len(states) == 6 and all(x.startswith("Done") for x in states), states
    expect(pc.p.locator("#sarah-panel .handoffs")).to_contain_text("H2")
    expect(pc.p.locator("#sarah-panel .stages li.now")).to_have_count(1)
    pid = pc.p.locator("#sarah-panel .pstatus").get_attribute("aria-label").split()[-1]
    pc.shot("sarah-patient-status")
    pc.p.locator("#sarah-panel .pstatus .links button", has_text="Open patient record").click()
    expect(pc.p.locator(".modal")).to_contain_text(pid, timeout=20000)
    pc.p.keyboard.press("Escape")


@flow("Explain mode: click anything on a page to get a brief, without using it, for every screen")
def explain(us):
    hn = us["headnurse"]
    hn.open("command-center")
    before = hn.p.evaluate("location.hash")
    hn.btn("Explain", exact=True).click()
    expect(hn.p.locator(".explain-bar")).to_be_visible()
    hn.p.locator(".kpi").first.click()
    pop = hn.p.locator(".explain-pop")
    expect(pop).to_contain_text("Indicator")
    assert hn.p.evaluate("location.hash") == before, "a click in explain mode must not navigate"
    hn.shot("explain-indicator")
    hn.p.locator('.side [data-screen="workforce"]').click()
    expect(pop).to_contain_text("Menu item")
    expect(pop).to_contain_text("Workforce")
    hn.p.locator('[data-explain="bell"]').click()
    expect(pop).to_contain_text("Notifications")
    hn.p.locator(".launch.sarah").click()
    expect(pop).to_contain_text("Sarah")
    assert hn.p.locator("#sarah-panel:not([hidden])").count() == 0, "explain mode must not open Sarah"
    hn.p.keyboard.press("Escape"); hn.p.keyboard.press("Escape")
    expect(hn.p.locator(".explain-bar")).to_have_count(0)
    checked = 0
    for who, u in us.items():  # every persona, every screen it may open
        u.btn("Explain", exact=True).click()
        for screen in u.api("/me")["screens"]:
            u.open(screen)
            u.p.locator("main h1").first.click()
            p = u.p.locator(".explain-pop")
            expect(p).to_be_visible()
            assert p.locator("header b").inner_text().strip() and len(p.locator("p").first.inner_text()) > 30, (who, screen)
            checked += 1
        if who != "headnurse":
            u.p.keyboard.press("Escape"); u.p.keyboard.press("Escape")
    assert checked >= 100, checked
    hn.open("command-center")
    hn.p.locator(".kpi").first.click()
    hn.btn("Ask Copilot about this").click()
    expect(hn.p.locator("#copilot-panel .msg.me")).to_contain_text("Explain", timeout=10000)
    expect(hn.p.locator(".explain-bar")).to_have_count(0)
    hn.btn("Close Copilot", exact=True).click()


@flow("Network lead: scenario records, what-if, risk monitoring, compliance and audit export")
def lead(us):
    c = us["command"]
    c.open("scenarios")
    c.btn("View records").click()
    expect(c.p.locator(".modal table").first).to_be_visible()
    c.p.keyboard.press("Escape")
    c.open("whatif")
    c.p.locator("input[type=range]").nth(1).fill("20")
    c.p.wait_for_timeout(900)
    c.open("escalations")
    c.btn("Move to monitoring").click()
    c.field("Reason").fill("Reviewed in the browser test")
    c.btn("Confirm", exact=True).click()
    expect(c.p.locator(".toast")).to_contain_text("monitored")
    c.open("audit")
    with c.p.expect_download() as dl:
        c.btn("Export CSV").click()
    assert Path(dl.value.path()).read_text(encoding="utf-8").startswith("time_utc")


@flow("Administrator: Gemini status, disable and enable an account, demo refresh")
def admin(us):
    a = us["admin"]
    a.open("admin")
    a.btn("Test the connection").click()
    expect(a.p.locator(".notice", has_text="Gemini").first).to_be_visible(timeout=40000)
    a.btn("Refresh demonstration records").click()
    expect(a.p.locator(".toast")).to_contain_text("current")
    a.open("users")
    row = a.p.locator("tr", has_text="Rohan Menon")
    a.btn("Disable", row, exact=True).click()
    expect(row).to_contain_text("Disabled")
    lead = us["command"]
    lead.open("network"), lead.open("analytics")
    lead.p.wait_for_selector(".signin", timeout=15000)
    lead.errors.clear()
    a.btn("Enable", row, exact=True).click()
    expect(row).to_contain_text("Active")
    return "a disabled account loses its session"


@flow("Classic view opens, returns, and sign-out ends the session")
def classic(us):
    hn = us["headnurse"]
    hn.btn("Your account").click()
    hn.btn("Classic view").click()
    hn.p.get_by_role("button", name="Back to Care Compass").click(timeout=20000)
    hn.p.wait_for_selector(".cc .menu", state="attached")
    token = hn.p.evaluate("localStorage.getItem('cc-token')")
    hn.btn("Your account").click()
    hn.btn("Sign out").click()
    hn.p.wait_for_selector(".signin")
    code = hn.p.evaluate("([a,t])=>fetch(a+'/api/command/me',{headers:{Authorization:'Bearer '+t}}).then(r=>r.status)", [PAGE_API, token])
    assert code == 401, f"a signed-out token still answers {code}"
    hn.errors.clear()


def flows(b):
    us = {w: User(b, w) for w in ACC}
    us["admin"].open("admin")
    us["admin"].btn("Refresh demonstration records").click()  # gives a repeated run fresh records
    expect(us["admin"].p.locator(".toast")).to_contain_text("current")
    for fn in (device_failure, recall, weather, missed, equipment, reject, procurement, gaps, care, maintenance, record_actions, agents, assistants, explain, lead, admin, *([password_reset] if "reset" in sys.argv else []), classic):
        fn(us)
    errs = {w: u.errors[:4] for w, u in us.items() if u.errors}
    record("No console error or failed request during the flows", not errs, str(errs) if errs else "")


def signin(b):
    c = b.new_context()
    p = c.new_page()
    p.goto(WEB)
    p.get_by_label("User name or email").fill("nobody@carecompass.demo")
    p.get_by_label("Password", exact=True).fill("wrong-password")
    p.get_by_role("button", name="Sign in").click()
    expect(p.get_by_role("alert")).to_be_visible()
    text = p.locator("body").inner_text()
    record("One sign-in page; wrong details show an error; no CARE/DEVICE switch", "CARE/DEVICE" not in text and p.locator("form").count() == 1)
    errors = []
    p.on("response", lambda r: errors.append(f"{r.status} {r.url.split('?')[0]}") if r.status >= 400 else None)
    p.goto(WEB + "/patient")
    p.get_by_text("Patient Emergency Support").first.wait_for()
    p.wait_for_timeout(2500)
    record("The patient device page works with its own signed token", not errors, "; ".join(errors[:4]))
    c.close()


if __name__ == "__main__":
    want = {a for a in sys.argv[1:] if a in ("screens", "flows", "mobile")} or {"screens", "flows", "mobile"}
    with sync_playwright() as pw:
        exe = os.environ.get("E2E_CHROME")
        browser = pw.chromium.launch(**({"executable_path": exe} if exe else {}), args=["--no-sandbox"] if os.name != "nt" else [])
        signin(browser)
        if "flows" in want:
            flows(browser)
        if "screens" in want:
            screens(browser)
        if "mobile" in want:
            screens(browser, (390, 844), "mobile-")
        browser.close()
    failed = [r for r in results if not r[1]]
    print(f"{len(results) - len(failed)} passed, {len(failed)} failed")
    sys.exit(1 if failed else 0)
