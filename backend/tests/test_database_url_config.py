import unittest
from urllib.parse import quote

from app.config import Settings


DB_USER = "care user@/"
DB_PASSWORD = "p@ss:/?#%"


def make_settings(database_url, db_host="127.0.0.1", db_name="care_compass_local"):
    return Settings(
        _env_file=None,
        database_url=database_url,
        db_host=db_host,
        db_port=55432,
        db_name=db_name,
        db_user=DB_USER,
        db_password=DB_PASSWORD,
        pgsslmode="disable",
        backend_host="127.0.0.1",
        backend_port=8000,
        frontend_host="127.0.0.1",
        frontend_port=5173,
        carecompass_session_secret="unit-test-session-secret",
        sarah_copilot_idle_ttl_minutes=120,
        sarah_copilot_absolute_ttl_hours=24,
        sarah_copilot_max_messages=40,
        sarah_copilot_max_context_chars=32000,
    )


class DatabaseUrlConfigTests(unittest.TestCase):
    def setUp(self):
        self.database_url = (
            f"postgresql://{quote(DB_USER, safe='')}:{quote(DB_PASSWORD, safe='')}"
            "@127.0.0.1:55432/care_compass_local"
        )

    def test_matching_encoded_credentials_are_accepted(self):
        self.assertEqual(make_settings(self.database_url).database_url, self.database_url)

    def test_blank_url_is_built_from_database_settings(self):
        self.assertEqual(make_settings(" ").database_url, self.database_url)

    def test_blank_url_brackets_ipv6_and_encodes_database_name(self):
        database_name = "care compass/local"
        expected = (
            f"postgresql://{quote(DB_USER, safe='')}:{quote(DB_PASSWORD, safe='')}"
            f"@[::1]:55432/{quote(database_name, safe='')}"
        )
        settings = make_settings("", db_host="::1", db_name=database_name)
        self.assertEqual(settings.database_url, expected)
        self.assertEqual(make_settings(expected, db_host="::1", db_name=database_name).database_url, expected)

    def test_mismatching_username_is_rejected_without_exposing_credentials(self):
        wrong_url = self.database_url.replace(quote(DB_USER, safe=''), "other")
        with self.assertRaises(ValueError) as caught:
            make_settings(wrong_url)
        self.assertIn("DATABASE_URL must be a PostgreSQL URL matching", str(caught.exception))
        self.assertNotIn(DB_PASSWORD, str(caught.exception))

    def test_mismatching_password_is_rejected_without_exposing_credentials(self):
        wrong_url = self.database_url.replace(quote(DB_PASSWORD, safe=''), "wrong")
        with self.assertRaises(ValueError) as caught:
            make_settings(wrong_url)
        self.assertIn("DATABASE_URL must be a PostgreSQL URL matching", str(caught.exception))
        self.assertNotIn(DB_PASSWORD, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
