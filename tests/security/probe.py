"""Black-box security checks against a running local copy: python tests/security/probe.py

Only the local addresses are contacted. The last check locks one made-up account name for five minutes.
"""
import base64
import json
import re
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import ACCOUNTS, API, ROOT, WEB, http, login  # noqa: E402

out = []


def check(name, ok, detail=""):
    out.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}{f'  ({detail})' if detail else ''}")


spec = json.loads(http("GET", f"{API}/openapi.json")[2])
PUBLIC = {("GET", "/"), ("GET", "/api/health"), ("POST", "/api/auth/login"), ("GET", "/api/agent-health"), ("GET", "/api/iot/config"), ("POST", "/api/iot/simulator-token"), ("POST", "/api/iot/trigger"), ("POST", "/api/iot/qr-token"), ("GET", "/api/device/messages"), ("POST", "/api/device/messages")}  # health, sign-in, and device pages with their own signed tokens
open_routes, n = [], 0
for path, ops in spec["paths"].items():
    for method in ops:
        if method.upper() not in ("GET", "POST", "PATCH", "PUT", "DELETE") or (method.upper(), path) in PUBLIC:
            continue
        n += 1
        url = API + re.sub(r"\{[^}]+\}", "PAT000001", path)
        code = http(method.upper(), url, {} if method != "get" else None)[0]
        if code not in (401, 403):
            open_routes.append(f"{method.upper()} {path} {code}")
h6 = {"patient_id": "PAT000001", "specialty": "Cardiology", "messages": [{"role": "user", "content": "x"}]}
if http("POST", f"{API}/api/h6/explain", h6)[0] == 401:  # answers 422 to a malformed body before it checks the session
    open_routes = [r for r in open_routes if "/api/h6/explain" not in r]
check(f"{n} routes refuse a request without a session", not open_routes, "; ".join(open_routes[:12]))

T = {r: login(r) for r in ACCOUNTS}
nurse = T["Nurse"]
p, s = nurse.rsplit(".", 1)
for label, token in (("changed signature", p + "." + ("A" if s[0] != "A" else "B") + s[1:]), ("role changed in the payload", None), ("empty signature", p + ".")):
    if token is None:
        body = p.split(".")[-1]
        d = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        d["role"] = "Administrator"
        token = p[:len(p) - len(body)] + base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=") + "." + s
    check(f"Session token with {label} is refused", http("GET", f"{API}/api/command/me", token=token)[0] == 401)

C = f"{API}/api/command"
hosts = json.loads(http("GET", f"{C}/devices", token=T["Biomedical Engineer Manager"])[2])["hospital"]["hospital_id"]
other = "HOSP0001" if hosts != "HOSP0001" else "HOSP0002"
check("A hospital manager cannot read another hospital's devices", http("GET", f"{C}/devices?hospital_id={other}", token=T["Biomedical Engineer Manager"])[0] in (403, 404))
mine = {x["patient_id"] for x in json.loads(http("GET", f"{C}/patients", token=nurse)[2])["rows"]}
hers = next(x["patient_id"] for x in json.loads(http("GET", f"{C}/patients", token=T["Patient Care Coordinator"])[2])["rows"] if x["patient_id"] not in mine)
check("A nurse cannot open a patient of another nurse", http("GET", f"{C}/patients/{hers}", token=nurse)[0] in (403, 404), hers)
for role in ("Vendor Service Manager", "Logistics Manager", "Healthcare Command Lead", "Administrator"):
    check(f"{role} cannot open a patient record", http("GET", f"{C}/patients/{hers}", token=T[role])[0] == 403)
bad = [r for r in T if r != "Administrator" and any(http("GET", f"{C}/admin/{x}", token=T[r])[0] != 403 for x in ("health", "users", "security", "runs", "errors"))]
check("Only the administrator can use the administration routes", not bad, ", ".join(bad))

codes = set()
for q in ("' OR 1=1--", "'; DROP TABLE patients;--", "%' UNION SELECT login,password FROM accounts--", "\\", "%_%", "%00"):
    from urllib.parse import quote
    codes.add(http("GET", f"{C}/patients?q={quote(q)}", token=nurse)[0])
    codes.add(http("GET", f"{C}/audit?q={quote(q)}", token=nurse)[0])
after = {x["patient_id"] for x in json.loads(http("GET", f"{C}/patients", token=nurse)[2])["rows"]}
check("SQL text in search fields is treated as text", codes <= {200, 422} and after == mine, f"answers {sorted(codes)}")
check("Unknown input fields are refused", http("POST", f"{C}/whatif", {"absent_nurses": 1, "role": "Administrator"}, T["Logistics Manager"])[0] == 422)
check("A body over the limit is refused", http("POST", f"{C}/ask", raw=b'{"question":"' + b"a" * 1_200_000 + b'"}', token=nurse)[0] == 413)
code, _, body = http("GET", f"{C}/patients/..%2f..%2f.env", token=nurse)
check("A path outside the API does not return a file", code in (403, 404, 422) and b"DB_PASSWORD" not in body)

_, h, _ = http("GET", f"{API}/api/health", headers={"Origin": "https://evil.example"})
h = {k.lower(): v for k, v in h.items()}
check("Another website's origin is not allowed", "access-control-allow-origin" not in h)
check("API answers carry security headers", h.get("x-content-type-options") == "nosniff" and "content-security-policy" in h and "x-frame-options" in h)
_, w, page = http("GET", WEB + "/")
w = {k.lower(): v for k, v in w.items()}
check("The website sends a content security policy without eval", "script-src 'self'" in w.get("content-security-policy", "") and "unsafe-eval" not in w["content-security-policy"])
bundle = b"".join(http("GET", WEB + m)[2] for m in re.findall(r'/assets/[^"]+\.js', page.decode()))
dist = b"".join(f.read_bytes() for f in (ROOT / "dist").rglob("*.js")) if (ROOT / "dist").exists() else b""
env = {}
if (ROOT / ".env").exists():
    env = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines() if re.match(r"^[A-Z_]+=", line))
secrets = [v.strip().strip('"') for k, v in env.items() if re.search("PASSWORD|SECRET|KEY", k) and len(v.strip()) > 7] + [a[1] for a in ACCOUNTS.values()]
check("No secret or demo password is in the browser code", not any(x.encode() in bundle + dist for x in secrets), f"{len(secrets)} values searched")
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as k:
    try:
        k.connect(("192.0.2.1", 9))  # documentation address; a UDP connect sends nothing, it only selects the interface
        lan = k.getsockname()[0]
    except OSError:
        lan = "127.0.0.1"
if lan.startswith("127."):
    print("SKIP  Loopback binding: this computer reports no network address")
else:
    seen = []
    for port in (8000, 5173, 55432):
        with socket.socket() as k:
            k.settimeout(1)
            if k.connect_ex((lan, port)) == 0:
                seen.append(port)
    check("API, website and database do not answer on the network address", not seen, f"{lan}, open: {seen or 'none'}")

t2 = login("Logistics Manager")
http("POST", f"{API}/api/auth/logout", token=t2)
check("A signed-out session stops working", http("GET", f"{C}/me", token=t2)[0] == 401)
codes = [http("POST", f"{API}/api/auth/login", {"login": "probe@invalid.example", "password": "x" * 9})[0] for _ in range(7)]
check("Repeated wrong passwords are slowed down", 429 in codes, str(codes))
print(f"{sum(out)} passed, {len(out) - sum(out)} failed")
sys.exit(0 if all(out) else 1)
