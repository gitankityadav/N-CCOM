"""Manage the hashed local demo-account file (default: .local/auth/demo-accounts.json).

Run from the backend folder with the project virtual environment, for example:

    .venv\\Scripts\\python scripts\\demo_accounts.py migrate-legacy --from-ref 2d396a4
    .venv\\Scripts\\python scripts\\demo_accounts.py set-password --login 0001
    .venv\\Scripts\\python scripts\\demo_accounts.py list

Passwords are read with a hidden prompt (or one line on stdin with
--password-stdin), hashed with Argon2id and never printed or logged.
The file is refused anywhere git would track it.
"""
from __future__ import annotations

import argparse
import ast
import getpass
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.demo_accounts import (  # noqa: E402
    DEFAULT_ACCOUNTS_FILE, DemoAccount, DemoAccountError, hasher, normalize_login,
    parse_document, read_file, serialize, validate_profile,
)

REPO_ROOT = BACKEND.parent
LEGACY_SOURCE = "backend/app/auth.py"
LEGACY_TABLES = {"ACCOUNTS": "standard", "LOCAL_NURSE_TEST_ACCOUNTS": "local_test"}
MIN_NEW_PASSWORD = 12


def fail(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(2)


def ensure_untracked_location(path: Path) -> None:
    """Refuse a path inside this repository unless git ignores it."""
    try:
        path.resolve().relative_to(REPO_ROOT.resolve())
    except ValueError:
        return  # outside the repository
    if not (REPO_ROOT / ".git").exists():
        # An extracted copy has no git metadata; the .local folder is the only place that is always ignored.
        if (REPO_ROOT / ".local").resolve() in path.resolve().parents:
            return
        fail(f"{path} is inside the project but outside .local; it could be committed later")
    result = subprocess.run(["git", "-C", str(REPO_ROOT), "check-ignore", "-q", str(path.resolve())])
    if result.returncode != 0:
        fail(f"{path} is inside the repository and not git-ignored; it could be committed")


def load(path: Path) -> list[DemoAccount]:
    if not path.exists():
        return []
    try:
        return read_file(path)
    except DemoAccountError as exc:
        fail(str(exc))


def save(path: Path, accounts: list[DemoAccount]) -> None:
    ensure_untracked_location(path)
    document = serialize(accounts)
    parse_document(document)  # never write a file the server would reject
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".demo-accounts-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(document, handle, indent=2)
            handle.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    print(f"wrote {len(accounts)} account(s) to {path}")


def read_new_password(args, *, minimum: int = MIN_NEW_PASSWORD) -> str:
    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        password = getpass.getpass("New password: ")
        if getpass.getpass("Repeat password: ") != password:
            fail("passwords do not match")
    if len(password) < minimum:
        fail(f"password must be at least {minimum} characters")
    return password


def legacy_accounts(ref: str) -> list[DemoAccount]:
    """Hash the plaintext accounts defined in an earlier commit's auth.py without executing it."""
    shown = subprocess.run(["git", "-C", str(REPO_ROOT), "show", f"{ref}:{LEGACY_SOURCE}"],
                           capture_output=True, text=True)
    if shown.returncode != 0:
        fail(f"could not read {LEGACY_SOURCE} at {ref}")
    accounts = parse_legacy_source(shown.stdout)
    if not accounts:
        fail(f"no legacy accounts found in {LEGACY_SOURCE} at {ref}")
    return accounts


def parse_legacy_source(source: str) -> list[DemoAccount]:
    """Read literal ACCOUNTS dicts (login -> (password, profile)) and return hashed accounts."""
    grouped: dict[tuple, dict] = {}
    for node in ast.parse(source).body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
            continue
        scope = LEGACY_TABLES.get(node.targets[0].id)
        if scope is None:
            continue
        for login, (password, profile) in ast.literal_eval(node.value).items():
            key = (scope, password, tuple(sorted(profile.items())))
            entry = grouped.setdefault(key, {"logins": [], "password": password, "profile": profile, "scope": scope})
            entry["logins"].append(normalize_login(login))
    return [DemoAccount(tuple(e["logins"]), hasher.hash(e["password"]), validate_profile(e["profile"], ",".join(e["logins"])), e["scope"])
            for e in grouped.values()]


def find(accounts: list[DemoAccount], login: str) -> int:
    login = normalize_login(login)
    for index, account in enumerate(accounts):
        if login in account.logins:
            return index
    fail(f"no account uses login '{login}'")


def cmd_migrate_legacy(args) -> None:
    path = Path(args.file)
    if path.exists() and not args.force:
        fail(f"{path} already exists; pass --force to replace it")
    accounts = legacy_accounts(args.from_ref)
    save(path, accounts)
    print("migrated existing demo logins; passwords were hashed and not displayed.")
    print("Rotate them before sharing or pushing this repository: scripts/demo_accounts.py set-password --login <login>")


def cmd_add(args) -> None:
    path = Path(args.file)
    accounts = load(path)
    profile = {"name": args.name, "role": args.role}
    if args.employee_id:
        profile["employeeId"] = args.employee_id
    if args.nurse_id:
        profile["nurseId"] = args.nurse_id
    logins = tuple(normalize_login(login) for login in args.login)
    taken = {login for a in accounts for login in a.logins}
    if taken & set(logins):
        fail("login already exists: " + ", ".join(sorted(taken & set(logins))))
    try:
        profile = validate_profile(profile, "new account")
    except DemoAccountError as exc:
        fail(str(exc))
    accounts.append(DemoAccount(logins, hasher.hash(read_new_password(args)), profile, args.scope))
    save(path, accounts)


def cmd_set_password(args) -> None:
    path = Path(args.file)
    accounts = load(path)
    index = find(accounts, args.login)
    old = accounts[index]
    accounts[index] = DemoAccount(old.logins, hasher.hash(read_new_password(args)), old.profile, old.scope)
    save(path, accounts)
    print(f"password changed for {', '.join(old.logins)}")


def cmd_remove(args) -> None:
    path = Path(args.file)
    accounts = load(path)
    removed = accounts.pop(find(accounts, args.login))
    save(path, accounts)
    print(f"removed {', '.join(removed.logins)}")


def cmd_list(args) -> None:
    path = Path(args.file)
    for account in load(path):
        ident = account.profile.get("employeeId") or account.profile.get("nurseId") or "-"
        print(f"{account.profile['role']:<20} {ident:<9} {account.scope:<10} {', '.join(account.logins)}")


def cmd_validate(args) -> None:
    path = Path(args.file)
    if not path.exists():
        fail(f"{path} does not exist")
    ensure_untracked_location(path)
    print(f"{path}: {len(load(path))} valid account(s)")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", default=os.environ.get("CARECOMPASS_DEMO_ACCOUNTS_FILE") or str(DEFAULT_ACCOUNTS_FILE),
                        help="account file (default: CARECOMPASS_DEMO_ACCOUNTS_FILE or .local/auth/demo-accounts.json)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("migrate-legacy", help="hash the plaintext demo accounts from an earlier commit")
    p.add_argument("--from-ref", required=True, help="git commit whose backend/app/auth.py holds the legacy accounts")
    p.add_argument("--force", action="store_true", help="replace an existing account file")
    p.set_defaults(func=cmd_migrate_legacy)

    p = sub.add_parser("add", help="add an account")
    p.add_argument("--login", action="append", required=True, help="login name or email; repeat for aliases")
    p.add_argument("--name", required=True)
    p.add_argument("--role", required=True)
    p.add_argument("--employee-id")
    p.add_argument("--nurse-id")
    p.add_argument("--scope", choices=["standard", "local_test"], default="standard")
    p.add_argument("--password-stdin", action="store_true", help="read the password as one line from stdin")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("set-password", help="rotate one account's password")
    p.add_argument("--login", required=True)
    p.add_argument("--password-stdin", action="store_true")
    p.set_defaults(func=cmd_set_password)

    p = sub.add_parser("remove", help="remove an account")
    p.add_argument("--login", required=True)
    p.set_defaults(func=cmd_remove)

    sub.add_parser("list", help="list accounts (no hashes)").set_defaults(func=cmd_list)
    sub.add_parser("validate", help="check the file the server will load").set_defaults(func=cmd_validate)

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except DemoAccountError as exc:
        fail(str(exc))


if __name__ == "__main__":
    main()
