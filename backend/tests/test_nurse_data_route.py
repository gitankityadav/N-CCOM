import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.routes import data


class FakeCursor:
    def __init__(self):
        self.queries = []
        self.results = [[{"attname": "nurse_id"}], [{"nurse_id": "TEST", "full_name": "Test Nurse", "employment_status": "Active"}]]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, query, params=None):
        self.queries.append((query, params))

    def fetchall(self):
        return self.results.pop(0)


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def cursor(self, **_):
        return self._cursor


class NurseDataRouteTests(unittest.TestCase):
    def test_active_nurse_selector_escapes_percent_in_parameterized_query(self):
        cursor = FakeCursor()
        connection = FakeConnection(cursor)
        pool = SimpleNamespace(connection=lambda: connection)
        with patch.object(data, "get_actor", return_value={"role": "Nurse", "nurseId": "NUR-TEST"}), \
             patch.object(data, "get_db_pool", return_value=pool):
            result = data.get_table_data("nurses", SimpleNamespace(), limit=10, offset=0)

        self.assertEqual(len(result["rows"]), 1)
        query, params = cursor.queries[-1]
        self.assertIn("employment_status ILIKE 'active%%'", query)
        self.assertEqual(params, ("NUR-TEST",))


if __name__ == "__main__":
    unittest.main()
