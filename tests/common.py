"""Small HTTP helper shared by the security and performance scripts. Standard library only."""
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API, WEB = os.environ.get("E2E_API", "http://127.0.0.1:8000"), os.environ.get("E2E_WEB", "http://127.0.0.1:5173")
ACCOUNTS = {m[4].strip(): (m[2], m[3]) for line in (ROOT / ".local/auth/DEMO_PASSWORDS.md").read_text(encoding="utf-8").splitlines()
            if (m := re.match(r"\| [^|]+ \| `([^`]+)` \| `([^`]+)` \| `([^`]+)` \| ([^|]+) \|", line))}


def http(method, url, body=None, token=None, headers=None, raw=None):
    h = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {}), **(headers or {})}
    data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method=method, data=data, headers=h), timeout=60) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def login(role):
    user, password = ACCOUNTS[role]
    status, _, body = http("POST", f"{API}/api/auth/login", {"login": user, "password": password})
    if status != 200:
        raise SystemExit(f"Sign-in for {role} answered {status}")
    return json.loads(body)["access_token"]
