from __future__ import annotations

from contextlib import closing
import argparse
import math
import sqlite3
import time
from datetime import date, datetime, timedelta
from typing import Iterable

import requests

from app.utils.database import ensure_sqlite_directory, sqlite_db_path
from app.services.exchange_rates import parse_rate_date


BASE_CODE = "UAH"
SOURCE = "nbu"
DATE_FORMAT = "%Y-%m-%d"
NBU_DATE_FORMAT = "%Y%m%d"
NBU_URL = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange"


def _parse_date(value: str) -> date:
    return datetime.strptime(value, DATE_FORMAT).date()


def _date_range(start: date, end: date) -> Iterable[date]:
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def _load_currency_codes(database: sqlite3.Connection) -> set[str]:
    rows = database.execute("SELECT code FROM currencies ORDER BY id").fetchall()
    return {str(row[0]).upper() for row in rows}


def _fetch_nbu_rates(day: date) -> list[dict]:
    last_error: requests.RequestException | None = None
    for attempt in range(1, 4):
        try:
            response = requests.get(
                NBU_URL,
                params={"date": day.strftime(NBU_DATE_FORMAT), "json": ""},
                timeout=30,
            )
            response.raise_for_status()
            return response.json()
        except requests.RequestException as error:
            last_error = error
            if attempt == 3:
                break
            time.sleep(attempt * 2)

    raise RuntimeError(f"Failed to fetch NBU rates for {day.isoformat()}") from last_error


def seed_exchange_rates(start: date, end: date, *, missing_only: bool = False, progress=None) -> dict:
    if end < start:
        raise ValueError("End date must not be earlier than start date.")

    ensure_sqlite_directory()

    upsert_query = """
        INSERT INTO exchange_rates (base_code, target_code, rate, date, source)
        VALUES (:base_code, :target_code, :rate, :date, :source)
        ON CONFLICT(base_code, target_code, date, source) DO UPDATE SET
            rate = excluded.rate
    """

    inserted = 0
    skipped = 0
    days_imported = 0
    days_cached = 0
    unavailable = {}

    with closing(sqlite3.connect(sqlite_db_path())) as database, database:
        currency_codes = _load_currency_codes(database)
        currency_codes.discard(BASE_CODE)
        if not currency_codes:
            raise ValueError("No foreign currencies configured. Run seed_currencies first.")

        existing = {}
        if missing_only:
            for code, value, rate in database.execute(
                "SELECT target_code, date, rate FROM exchange_rates WHERE base_code = ? AND source = ?",
                (BASE_CODE, SOURCE),
            ):
                parsed = parse_rate_date(value)
                if parsed and rate is not None and math.isfinite(float(rate)) and float(rate) > 0:
                    existing.setdefault(parsed, set()).add(code)

        for day in _date_range(start, end):
            if missing_only and currency_codes <= existing.get(day, set()):
                days_cached += 1
                continue
            rows = []
            payload = _fetch_nbu_rates(day)
            if not isinstance(payload, list) or not payload:
                raise ValueError(f"NBU returned no rates for {day.isoformat()}; no rates invented.")
            for item in payload:
                if not isinstance(item, dict):
                    raise ValueError(f"Invalid NBU response for {day.isoformat()}")
                target_code = str(item.get("cc", "")).upper()
                if target_code not in currency_codes:
                    skipped += 1
                    continue

                rate = float(item["rate"])
                if not math.isfinite(rate) or rate <= 0 or parse_rate_date(item.get("exchangedate")) != day:
                    raise ValueError(f"Invalid NBU rate or date for {target_code} on {day.isoformat()}")

                rows.append(
                    {
                        "base_code": BASE_CODE,
                        "target_code": target_code,
                        "rate": rate,
                        "date": day.strftime("%d.%m.%Y"),
                        "source": SOURCE,
                    }
                )

            missing = currency_codes - {row["target_code"] for row in rows}
            if not rows:
                raise ValueError(f"No configured currencies returned on {day.isoformat()}")
            # NBU's published currency list can change. Keep real rows and report gaps.
            for code in missing:
                unavailable[code] = unavailable.get(code, 0) + 1
            database.executemany(upsert_query, rows)
            # Preserve completed days if the network fails later; --missing-only resumes safely.
            database.commit()
            inserted += len(rows)
            days_imported += 1
            if progress:
                progress(day, len(rows))

        database.commit()

    return {"upserted": inserted, "skipped": skipped, "days_imported": days_imported, "days_cached": days_cached, "unavailable_currency_days": unavailable}


def main() -> None:
    parser = argparse.ArgumentParser(description="Import NBU exchange rates for currencies in DB.")
    parser.add_argument("--start", default=(date.today() - timedelta(days=30)).isoformat(), help="Start date, inclusive, YYYY-MM-DD; default: 30 days ago.")
    parser.add_argument("--end", default=date.today().isoformat(), help="End date, inclusive, YYYY-MM-DD; default: today.")
    parser.add_argument("--missing-only", action="store_true", help="Skip dates with all configured currency rates already stored.")
    args = parser.parse_args()

    summary = seed_exchange_rates(
        start=_parse_date(args.start), end=_parse_date(args.end), missing_only=args.missing_only,
        progress=lambda day, count: print(f"{day.isoformat()}: {count} rates saved", flush=True),
    )
    print(f"Upserted exchange rates: {summary['upserted']}")
    print(f"Skipped non-configured currency rates: {summary['skipped']}")
    print(f"Imported days: {summary['days_imported']}; already complete days: {summary['days_cached']}")
    print(f"Not published by NBU (currency: day count): {summary['unavailable_currency_days']}")


if __name__ == "__main__":
    main()
