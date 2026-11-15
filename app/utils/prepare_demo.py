"""Create an isolated teaching demo from the repository's synthetic fixture."""
from __future__ import annotations

from contextlib import closing
import argparse
import calendar
import json
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash

from app import create_app
from app.config import BASE_DIR
from app.models import db
from app.utils.database import sqlite_db_path, sqlite_uri_for_path
from app.utils.migrate import migrate_database
from app.utils.script import (
    DEFAULT_SEED_FILE, _upsert_accounts, _upsert_categories, _upsert_budgets,
    _upsert_budget_categories, _upsert_transactions,
)


def prepare_demo(as_of: date) -> Path:
    source = Path(sqlite_db_path())
    target = Path(BASE_DIR) / "instance" / "demo.db"
    if target.exists() or target.resolve() == source.resolve():
        raise ValueError(f"Refusing to overwrite an existing database: {target}")
    if not source.is_file():
        raise ValueError("Prepare the main database and NBU rates first.")

    fixture = json.loads(DEFAULT_SEED_FILE.read_text(encoding="utf-8"))
    password = secrets.token_urlsafe(12)
    migrate_database(sqlite_uri_for_path(target))
    app = create_app({"SQLALCHEMY_DATABASE_URI": sqlite_uri_for_path(target)})
    month_start = as_of.replace(day=1)
    previous_month = month_start - timedelta(days=1)
    for account in fixture["accounts"]:
        account["name"] = "Demo: " + account["name"]
        account["note"] = "Synthetic teaching data; no bank connection."
    for budget in fixture["budgets"]:
        budget["start_date"] = month_start.isoformat()
        budget["end_date"] = as_of.replace(day=calendar.monthrange(as_of.year, as_of.month)[1]).isoformat()
    transactions = []
    last_fixture_day = max(datetime.fromisoformat(tx["date"]).day for tx in fixture["transactions"])
    for month_index, month in enumerate((previous_month, as_of)):
        for index, original in enumerate(fixture["transactions"]):
            transaction = dict(original)
            original_time = datetime.fromisoformat(transaction["date"])
            # Fit the current month's scenario into elapsed days; never invent future actuals.
            day = 1 + (original_time.day - 1) * (month.day - 1) // max(last_fixture_day - 1, 1)
            transaction["date"] = original_time.replace(year=month.year, month=month.month, day=day).isoformat(" ")
            transaction["id"] = 2001 + month_index * len(fixture["transactions"]) + index
            transaction["description"] = "[DEMO] " + transaction["description"]
            transactions.append(transaction)

    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst, dst:
        dst.execute("PRAGMA foreign_keys = ON")
        # This is a freshly created, empty demo. Copy the source currency IDs so
        # existing fixture references remain consistent with the source catalog.
        dst.execute('DELETE FROM currencies')
        # Only public reference data crosses from the real database into the demo.
        for table, columns in (
            ("currencies", "id, code, name, flag"),
            ("exchange_rates", "base_code, target_code, rate, date, source"),
        ):
            rows = src.execute(f"SELECT {columns} FROM {table}").fetchall()
            placeholders = ",".join("?" for _ in columns.split(","))
            dst.executemany(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", rows)
        dst.execute(
            "INSERT INTO users (id, username, email, password, role, type) VALUES (2, ?, ?, ?, 'user', 'personal')",
            ("demo_student", "demo@example.invalid", generate_password_hash(password)),
        )
        _upsert_accounts(dst, fixture["accounts"])
        _upsert_categories(dst, fixture["categories"])
        _upsert_budgets(dst, fixture["budgets"])
        _upsert_budget_categories(dst, fixture["budget_categories"])
        _upsert_transactions(dst, transactions)
        for title, amount, days in (("[DEMO] Rent", 12000, 3), ("[DEMO] Internet", 350, 5), ("[DEMO] Utilities", 1800, 8)):
            due = min(as_of + timedelta(days=days), as_of.replace(day=calendar.monthrange(as_of.year, as_of.month)[1]))
            dst.execute(
                "INSERT INTO planned_expenses (title, amount, due_date, is_required, status, currency_code, created_at, user_id) "
                "VALUES (?, ?, ?, 1, 'planned', 'UAH', ?, 2)",
                (title, amount, due.isoformat(), datetime.combine(as_of, datetime.min.time()).isoformat(" ")),
            )
        if dst.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Demo foreign key validation failed")
    with app.app_context():
        db.session.remove()
        db.engine.dispose()
    access = target.with_name("demo-access.txt")
    access.write_text(
        f"FinanceManager synthetic demo, prepared for {as_of.isoformat()}\n"
        f"URL: http://127.0.0.1:5001\nUsername: demo_student\nPassword: {password}\n"
        f"Transactions: {len(transactions)} (synthetic)\nStart: .\\env\\Scripts\\python.exe run_demo.py\n",
        encoding="utf-8",
    )
    return access


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()
    print(f"Demo created. Local login details: {prepare_demo(args.as_of)}")


if __name__ == "__main__":
    main()
