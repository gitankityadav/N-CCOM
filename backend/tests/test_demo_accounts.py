"""M1.1 authentication hardening: hashed demo accounts, production guard, login endpoint."""
from __future__ import annotations

import io
import json
import re
import secrets
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app import auth, demo_accounts
from app.demo_accounts import DemoAccount, DemoAccountError, DemoAccountStore, parse_document, serialize
from app.main import app

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
sys.path.insert(0, str(BACKEND / "scripts"))
import demo_accounts as cli  # noqa: E402  (backend/scripts/demo_accounts.py)

FAST = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)  # argon2id, cheap for tests
HEAD = {"name": "Emily Carter", "role": "Head Nurse", "employeeId": "NUR0001"}
NURSE = {"name": "Sophia Jones", "role": "Nurse", "nurseId": "NUR00017"}
ADMIN = {"name": "Test Administrator", "role": "Administrator"}


def settings(**overrides):
    values = dict(carecompass_demo_accounts="auto", carecompass_demo_accounts_file="", node_env="development",
                  carecompass_local_database_only=True, is_configured_local_database=True)
    values.update(overrides)
    return SimpleNamespace(**values)


def entry(logins, password, profile, scope="standard"):
    return {"logins": logins, "password_hash": FAST.hash(password), "profile": profile, "scope": scope}


def document(*entries):
    return {"version": 1, "environment": "local", "accounts": list(entries)}


class AccountFileValidationTests(unittest.TestCase):
    def test_valid_file_parses_and_normalizes_logins(self):
        accounts = parse_document(document(entry([" 0001 ", "Emily.Carter@CareCompass.com"], "pw-one-123456", HEAD)))
        self.assertEqual(accounts[0].logins, ("0001", "emily.carter@carecompass.com"))

    def test_rejects_unsafe_or_invalid_files(self):
        bad = {
            "plaintext password": document({**entry(["a.user"], "x" * 12, ADMIN), "password": "x" * 12}),
            "non-argon2id hash": document({**entry(["a.user"], "x" * 12, ADMIN), "password_hash": "$2b$12$abcdefghijklmnopqrstuv"}),
            "argon2i hash": document({**entry(["a.user"], "x" * 12, ADMIN),
                                      "password_hash": PasswordHasher(type=__import__("argon2").Type.I).hash("x")}),
            "unknown role": document(entry(["a.user"], "x" * 12, {"name": "X", "role": "Superuser"})),
            "nurse without nurseId": document(entry(["a.user"], "x" * 12, {"name": "X", "role": "Nurse"})),
            "second head nurse": document(entry(["a.user"], "x" * 12, {**HEAD, "employeeId": "NUR0002"})),
            "extra profile field": document(entry(["a.user"], "x" * 12, {**ADMIN, "isAdmin": True})),
            "duplicate login": document(entry(["a.user"], "x" * 12, ADMIN), entry(["A.User"], "y" * 12, ADMIN)),
            "production environment": {**document(entry(["a.user"], "x" * 12, ADMIN)), "environment": "production"},
            "wrong version": {**document(entry(["a.user"], "x" * 12, ADMIN)), "version": 2},
            "bad scope": document(entry(["a.user"], "x" * 12, ADMIN, scope="global")),
            "bad login characters": document(entry(["a user;drop"], "x" * 12, ADMIN)),
        }
        for label, doc in bad.items():
            with self.subTest(label), self.assertRaises(DemoAccountError):
                parse_document(doc)

    def test_errors_never_contain_password_material(self):
        secret = "Sup3r-Secret-Value"
        try:
            parse_document(document({**entry(["a.user"], secret, ADMIN), "password": secret}))
        except DemoAccountError as exc:
            self.assertNotIn(secret, str(exc))


class ProductionGuardTests(unittest.TestCase):
    def test_production_never_enables_demo_accounts(self):
        self.assertFalse(demo_accounts.demo_accounts_enabled(settings(node_env="production")))
        self.assertFalse(demo_accounts.demo_accounts_enabled(settings(node_env="production", carecompass_demo_accounts="disabled")))

    def test_requesting_demo_accounts_in_production_is_a_startup_error(self):
        for overrides in ({"carecompass_demo_accounts": "enabled"}, {"carecompass_demo_accounts_file": "C:/x.json"}):
            with self.subTest(overrides), self.assertRaises(DemoAccountError):
                DemoAccountStore(settings(node_env="production", **overrides))

    def test_local_modes(self):
        self.assertTrue(demo_accounts.demo_accounts_enabled(settings()))
        self.assertFalse(demo_accounts.demo_accounts_enabled(settings(is_configured_local_database=False)))
        self.assertFalse(demo_accounts.demo_accounts_enabled(settings(carecompass_local_database_only=False)))
        self.assertFalse(demo_accounts.demo_accounts_enabled(settings(carecompass_demo_accounts="disabled")))
        self.assertTrue(demo_accounts.demo_accounts_enabled(settings(carecompass_demo_accounts="enabled", is_configured_local_database=False)))
        with self.assertRaises(DemoAccountError):
            demo_accounts.demo_accounts_enabled(settings(carecompass_demo_accounts="yes"))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "accounts.json"
        self.head_pw, self.nurse_pw, self.test_pw = (secrets.token_urlsafe(16) for _ in range(3))
        self.path.write_text(json.dumps(document(
            entry(["0001", "emily.carter@carecompass.com"], self.head_pw, HEAD),
            entry(["nurse.sophia.jones@carecompass.com"], self.nurse_pw, NURSE),
            entry(["nurse.local@carecompass.com"], self.test_pw, {**NURSE, "nurseId": "NUR00134"}, scope="local_test"),
        )), encoding="utf-8")

    def tearDown(self):
        self.dir.cleanup()

    def store(self, **overrides):
        return DemoAccountStore(settings(carecompass_demo_accounts_file=str(self.path), **overrides))

    def test_correct_credentials_return_profile_only(self):
        profile = self.store().authenticate(" EMILY.CARTER@carecompass.com ", self.head_pw)
        self.assertEqual(profile, HEAD)

    def test_wrong_unknown_and_malformed_credentials_fail(self):
        store = self.store()
        self.assertIsNone(store.authenticate("0001", self.nurse_pw))
        self.assertIsNone(store.authenticate("0001", ""))
        self.assertIsNone(store.authenticate("0001", None))
        self.assertIsNone(store.authenticate("0001", {"$ne": ""}))
        self.assertIsNone(store.authenticate("0001", self.head_pw + "x" * 2000))
        self.assertIsNone(store.authenticate("nobody@carecompass.com", self.head_pw))

    def test_unknown_login_still_runs_a_password_hash_check(self):
        store = self.store()
        with patch.object(demo_accounts, "hasher", MagicMock(wraps=demo_accounts.hasher)) as wrapped:
            store.authenticate("nobody@carecompass.com", "whatever-password")
        self.assertEqual(wrapped.verify.call_count, 1)

    def test_local_test_accounts_only_with_the_isolated_local_database(self):
        self.assertIsNotNone(self.store().authenticate("nurse.local@carecompass.com", self.test_pw))
        remote = self.store(carecompass_demo_accounts="enabled", is_configured_local_database=False)
        self.assertIsNone(remote.authenticate("nurse.local@carecompass.com", self.test_pw))
        self.assertIsNotNone(remote.authenticate("0001", self.head_pw))

    def test_disabled_store_rejects_valid_credentials(self):
        self.assertIsNone(self.store(carecompass_demo_accounts="disabled").authenticate("0001", self.head_pw))

    def test_file_changes_are_picked_up(self):
        store = self.store()
        self.assertIsNotNone(store.authenticate("0001", self.head_pw))
        new_pw = secrets.token_urlsafe(16)
        self.path.write_text(json.dumps(document(entry(["0001"], new_pw, HEAD))) + "\n ", encoding="utf-8")
        self.assertIsNone(store.authenticate("0001", self.head_pw))
        self.assertEqual(store.authenticate("0001", new_pw), HEAD)

    def test_invalid_file_fails_startup_check(self):
        self.path.write_text(json.dumps(document({**entry(["a.user"], "x" * 12, ADMIN), "password": "x"})), encoding="utf-8")
        with self.assertRaises(DemoAccountError):
            self.store().check_configuration()


class LoginEndpointTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "accounts.json"
        self.pw = secrets.token_urlsafe(16)
        self.path.write_text(json.dumps(document(entry(["0001"], self.pw, HEAD), entry(["admin.test@example.test"], self.pw, ADMIN))), encoding="utf-8")
        self.previous = auth._store
        self.client = TestClient(app)

    def tearDown(self):
        auth._store = self.previous
        self.dir.cleanup()

    def use(self, **overrides):
        auth._store = DemoAccountStore(settings(carecompass_demo_accounts_file=str(self.path), **overrides))

    def login(self, login, password):
        return self.client.post("/api/auth/login", json={"login": login, "password": password})

    def test_valid_login_issues_a_session_and_never_returns_secrets(self):
        self.use()
        response = self.login("0001", self.pw)
        self.assertEqual(response.status_code, 200)
        body = response.text
        self.assertEqual(response.json()["user"], {**HEAD, "email": "0001"})
        self.assertNotIn(self.pw, body)
        self.assertNotIn("argon2", body)
        actor = auth.get_actor(SimpleNamespace(headers={"authorization": "Bearer " + response.json()["access_token"]}))
        self.assertEqual(actor["employeeId"], "NUR0001")

    def test_failures_share_one_generic_message(self):
        self.use()
        responses = [self.login("0001", "wrong-password"), self.login("nobody@example.test", self.pw),
                     self.login("0001", ""), self.client.post("/api/auth/login", json={"login": "0001"})]
        self.assertEqual({r.status_code for r in responses}, {401})
        self.assertEqual({r.json()["detail"] for r in responses}, {"Employee ID/email or password is incorrect."})

    def test_production_rejects_even_valid_demo_credentials(self):
        # The default account file exists on a developer machine; production must still refuse it.
        auth._store = DemoAccountStore(settings(node_env="production"))
        with patch.object(demo_accounts, "DEFAULT_ACCOUNTS_FILE", self.path):
            response = self.login("0001", self.pw)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Employee ID/email or password is incorrect.")

    def test_missing_account_file_is_reported_without_details(self):
        self.path.unlink()
        self.use()
        response = self.login("0001", self.pw)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(str(self.path), response.text)


class MigrationUtilityTests(unittest.TestCase):
    LEGACY = '''
ACCOUNTS = {
    "0001": ("Legacy-Head-1", {"name": "Emily Carter", "role": "Head Nurse", "employeeId": "NUR0001"}),
    "nur0001": ("Legacy-Head-1", {"name": "Emily Carter", "role": "Head Nurse", "employeeId": "NUR0001"}),
    "nurse.a@carecompass.com": ("Legacy-Nurse-2", {"name": "A", "role": "Nurse", "nurseId": "NUR00002"}),
}
LOCAL_NURSE_TEST_ACCOUNTS = {
    "nurse.b@carecompass.com": ("Legacy-Nurse-3", {"name": "B", "role": "Nurse", "nurseId": "NUR00003"}),
}
'''

    def test_legacy_migration_hashes_and_groups_aliases(self):
        accounts = cli.parse_legacy_source(self.LEGACY)
        by_login = {login: a for a in accounts for login in a.logins}
        self.assertEqual(len(accounts), 3)
        self.assertIs(by_login["0001"], by_login["nur0001"])
        self.assertEqual(by_login["nurse.b@carecompass.com"].scope, "local_test")
        self.assertTrue(demo_accounts.hasher.verify(by_login["0001"].password_hash, "Legacy-Head-1"))
        written = json.dumps(serialize(accounts))
        for secret in ("Legacy-Head-1", "Legacy-Nurse-2", "Legacy-Nurse-3"):
            self.assertNotIn(secret, written)

    def test_add_and_rotate_from_stdin_outside_the_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "accounts.json")
            first, second = secrets.token_urlsafe(16), secrets.token_urlsafe(16)
            with patch("sys.stdin", io.StringIO(first + "\n")), patch("sys.stdout", io.StringIO()) as out:
                cli.main(["--file", path, "add", "--login", "admin.test@example.test", "--name", "Test Admin",
                          "--role", "Administrator", "--password-stdin"])
            self.assertNotIn(first, out.getvalue())
            with patch("sys.stdin", io.StringIO(second + "\n")), patch("sys.stdout", io.StringIO()):
                cli.main(["--file", path, "set-password", "--login", "admin.test@example.test", "--password-stdin"])
            stored = Path(path).read_text(encoding="utf-8")
            self.assertNotIn(first, stored)
            self.assertNotIn(second, stored)
            store = DemoAccountStore(settings(carecompass_demo_accounts_file=path))
            self.assertIsNone(store.authenticate("admin.test@example.test", first))
            self.assertEqual(store.authenticate("admin.test@example.test", second)["role"], "Administrator")

    def test_rejects_short_new_passwords_and_invalid_roles(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "accounts.json")
            for args, password in ((["--role", "Administrator"], "short"), (["--role", "Root"], secrets.token_urlsafe(16))):
                with self.subTest(args), patch("sys.stdin", io.StringIO(password + "\n")), \
                        patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
                    cli.main(["--file", path, "add", "--login", "x.user@example.test", "--name", "X", *args, "--password-stdin"])
            self.assertFalse(Path(path).exists())

    def test_refuses_to_write_a_tracked_location(self):
        tracked = REPO / "backend" / "app" / "demo-accounts.json"
        with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
            cli.ensure_untracked_location(tracked)
        cli.ensure_untracked_location(REPO / ".local" / "auth" / "demo-accounts.json")  # git-ignored: allowed


class NoPlaintextCredentialSourceTests(unittest.TestCase):
    def test_auth_source_holds_no_account_table(self):
        source = (BACKEND / "app" / "auth.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"ACCOUNTS\s*=")
        self.assertNotRegex(source, r'\(\s*"[^"]{6,}"\s*,\s*\{\s*"name"')

    def test_login_page_shows_no_password(self):
        source = (REPO / "src" / "components" / "Login.jsx").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"Password\s+[A-Za-z0-9]+[@!#$%][A-Za-z0-9]", source))
        self.assertNotIn("demo:", source.lower())


if __name__ == "__main__":
    unittest.main()
