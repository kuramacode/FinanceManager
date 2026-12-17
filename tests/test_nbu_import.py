from contextlib import closing
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from app.utils.seed_exchange_rates_nbu import seed_exchange_rates
from app.content.manage.currency_service import _preferred_rate_date


class TestNbuImport(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = str(Path(self.directory.name) / "rates.db")
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.executescript("""
                CREATE TABLE currencies (id INTEGER PRIMARY KEY, code TEXT);
                INSERT INTO currencies VALUES (1, 'USD'), (2, 'EUR');
                CREATE TABLE exchange_rates (base_code TEXT, target_code TEXT, rate REAL,
                    date TEXT, source TEXT, UNIQUE(base_code, target_code, date, source));
            """)
        self.path_patch = patch("app.utils.seed_exchange_rates_nbu.sqlite_db_path", return_value=self.path)
        self.path_patch.start()
        self.addCleanup(self.path_patch.stop)
        self.rows = [
            {"cc": "USD", "rate": 40, "exchangedate": "13.11.2026"},
            {"cc": "EUR", "rate": 45, "exchangedate": "13.11.2026"},
        ]
        self.day = date(2026, 11, 13)

    def test_import_is_idempotent_and_complete_days_skip_network(self):
        with patch("app.utils.seed_exchange_rates_nbu._fetch_nbu_rates", return_value=self.rows) as fetch:
            seed_exchange_rates(self.day, self.day)
            seed_exchange_rates(self.day, self.day)
            result = seed_exchange_rates(self.day, self.day, missing_only=True)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(result["days_cached"], 1)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM exchange_rates").fetchone()[0], 2)

    def test_empty_future_response_does_not_create_rates(self):
        with patch("app.utils.seed_exchange_rates_nbu._fetch_nbu_rates", return_value=[]):
            with self.assertRaisesRegex(ValueError, "no rates"):
                seed_exchange_rates(self.day, self.day)
        with closing(sqlite3.connect(self.path)) as connection, connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM exchange_rates").fetchone()[0], 0)

    def test_unpublished_currency_is_reported_without_inventing_a_value(self):
        with patch("app.utils.seed_exchange_rates_nbu._fetch_nbu_rates", return_value=self.rows[:1]):
            result = seed_exchange_rates(self.day, self.day)
        self.assertEqual(result["unavailable_currency_days"], {"EUR": 1})
        self.assertEqual(result["upserted"], 1)

    def test_invalid_rate_or_wrong_date_rejects_whole_day(self):
        for changes in ({"rate": float("nan")}, {"rate": -1}, {"exchangedate": "14.11.2026"}):
            with self.subTest(changes=changes):
                rows = [self.rows[0], {**self.rows[1], **changes}]
                with patch("app.utils.seed_exchange_rates_nbu._fetch_nbu_rates", return_value=rows):
                    with self.assertRaises(ValueError):
                        seed_exchange_rates(self.day, self.day)
                with closing(sqlite3.connect(self.path)) as connection, connection:
                    self.assertEqual(connection.execute("SELECT count(*) FROM exchange_rates").fetchone()[0], 0)

    def test_completed_day_survives_a_later_network_failure(self):
        with patch("app.utils.seed_exchange_rates_nbu._fetch_nbu_rates", side_effect=[self.rows, RuntimeError("offline")]):
            with self.assertRaises(RuntimeError):
                seed_exchange_rates(self.day, date(2026, 11, 14))
        with closing(sqlite3.connect(self.path)) as connection, connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM exchange_rates").fetchone()[0], 2)

    def test_morning_uses_current_effective_date(self):
        self.assertEqual(_preferred_rate_date("13.11.2026 09:00:00"), self.day)


if __name__ == "__main__":
    unittest.main()
