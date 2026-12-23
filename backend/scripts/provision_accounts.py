"""Provision the local demonstration accounts.

    python scripts/provision_accounts.py           install the shipped accounts if none exist
    python scripts/provision_accounts.py --rotate  give every account a new random password

backend/seed/demo-accounts.json lists the accounts (logins, role, scope). On first install every account gets a new random
password; the passwords are written only to .local/auth/DEMO_PASSWORDS.md on this computer (git-ignored), never to the
repository. --rotate replaces them and rewrites that file.
"""
import json
import os
import secrets
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from dataclasses import replace  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.demo_accounts import accounts_file, demo_accounts_enabled, hasher, parse_document, read_file, serialize  # noqa: E402

SEED = BACKEND / "seed" / "demo-accounts.json"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


PERSONA = {"Patient Care Coordinator": "Patient Care Coordinator", "Nurse": "Clinical Care Nurse", "Healthcare Command Lead": "Healthcare Command Lead",
           "Biomedical Engineer Manager": "Hospital Biomedical Engineer Manager", "Vendor Service Manager": "MedTech Vendor Service Manager",
           "Logistics Manager": "Logistics & Supply Chain Manager", "Administrator": "Administrator", "Head Nurse": "Head Nurse"}


def with_new_passwords(accounts):
    """Give every account a random password. Returns the updated accounts and the sign-in table for this computer."""
    out, rows = [], []
    for a in accounts:
        password = f"Cc-{secrets.token_urlsafe(12)}"
        out.append(replace(a, password_hash=hasher.hash(password)))
        name = next((x for x in a.logins if "@" not in x), a.logins[0])
        email = next((x for x in a.logins if "@" in x), "")
        role = a.profile["role"]
        rows.append(f"| {PERSONA.get(role, role)} | `{name}` | `{email}` | `{password}` | {role} |")
    table = ("# Demonstration passwords for this installation\n\nCreated on this computer by backend/scripts/provision_accounts.py. "
             "Never commit or publish this file.\n\n| Persona | User name | Email | Temporary password | System role |\n|---|---|---|---|---|\n" + "\n".join(rows) + "\n")
    return out, table


def main() -> int:
    s = get_settings()
    if not demo_accounts_enabled(s):
        print("Demonstration accounts are disabled in this environment; nothing was changed.")
        return 0
    path = accounts_file(s)
    if "--rotate" in sys.argv:
        accounts, table = with_new_passwords(read_file(path) if path.exists() else parse_document(json.loads(SEED.read_text(encoding="utf-8"))))
        write(path, json.dumps(serialize(accounts), indent=2))
        write(path.parent / "DEMO_PASSWORDS.md", table)
        print(f"Rotated {len(accounts)} accounts. New passwords: {path.parent / 'DEMO_PASSWORDS.md'} (this computer only).")
        return 0
    if path.exists():
        print(f"{len(read_file(path))} accounts are already installed; nothing was changed.")
        return 0
    accounts, table = with_new_passwords(parse_document(json.loads(SEED.read_text(encoding="utf-8"))))
    write(path, json.dumps(serialize(accounts), indent=2))
    write(path.parent / "DEMO_PASSWORDS.md", table)
    print(f"Installed {len(accounts)} demonstration accounts with new random passwords: {path.parent / 'DEMO_PASSWORDS.md'} (this computer only).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
