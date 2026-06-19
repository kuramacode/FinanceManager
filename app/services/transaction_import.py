from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy.exc import SQLAlchemyError
from werkzeug.datastructures import FileStorage

from app.i18n import translate as t
from app.models import db
from app.models.transactions import Transactions
from app.services.transaction_service import TRANSACTION_TYPES, load_transaction_reference_data

MAX_IMPORT_BYTES = 2 * 1024 * 1024

HEADER_ALIASES = {
    "amount": "amount",
    "sum": "amount",
    "value": "amount",
    "total": "amount",
    "description": "description",
    "desc": "description",
    "name": "description",
    "title": "description",
    "memo": "description",
    "note": "description",
    "date": "date",
    "datetime": "date",
    "date_time": "date",
    "timestamp": "date",
    "transaction_date": "date",
    "time": "time",
    "transaction_time": "time",
    "category": "category",
    "category_name": "category",
    "category_id": "category",
    "type": "type",
    "transaction_type": "type",
    "account": "account",
    "account_name": "account",
    "account_id": "account",
    "currency": "currency",
    "currency_code": "currency",
    "currencycode": "currency",
}

REQUIRED_COLUMNS = {"amount", "date", "type", "category"}

DATE_TIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
)

DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d.%m.%Y",
    "%d/%m/%Y",
    "%m/%d/%Y",
)

TIME_FORMATS = ("%H:%M:%S", "%H:%M")

TYPE_ALIASES = {
    "income": "income",
    "in": "income",
    "credit": "income",
    "deposit": "income",
    "profit": "income",
    "+": "income",
    "expense": "expense",
    "expenses": "expense",
    "out": "expense",
    "debit": "expense",
    "withdrawal": "expense",
    "spend": "expense",
    "spending": "expense",
    "-": "expense",
    "transfer": "transfer",
    "move": "transfer",
}


@dataclass
class TransactionImportError:
    row_number: int | None
    message: str


@dataclass
class TransactionImportResult:
    imported_count: int = 0
    skipped_count: int = 0
    errors: list[TransactionImportError] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.imported_count and self.skipped_count:
            return "warning"
        if self.imported_count:
            return "success"
        return "error"


def format_import_feedback(result: TransactionImportResult, *, max_errors: int = 5) -> str:
    message = t(
        "transactions.import_result",
        imported=result.imported_count,
        skipped=result.skipped_count,
    )
    if not result.errors:
        return message

    visible_errors = result.errors[:max_errors]
    error_lines = [
        t("transactions.import_error_item", row=error.row_number, message=error.message)
        if error.row_number
        else error.message
        for error in visible_errors
    ]
    remaining = len(result.errors) - len(visible_errors)
    if remaining > 0:
        error_lines.append(t("transactions.import_more_errors", count=remaining))

    return "\n".join([message, t("transactions.import_error_prefix"), *error_lines])


def import_transactions_from_csv(user_id: int, file_storage: FileStorage | None) -> TransactionImportResult:
    result = TransactionImportResult()

    if file_storage is None or not (file_storage.filename or "").strip():
        result.errors.append(TransactionImportError(None, t("errors.csv_file_required")))
        return result

    try:
        text = _read_csv_text(file_storage)
        rows, fieldnames = _read_csv_rows(text)
        _validate_headers(fieldnames)
    except ValueError as exc:
        result.errors.append(TransactionImportError(None, str(exc)))
        return result

    if not rows:
        result.errors.append(TransactionImportError(None, t("errors.csv_no_rows")))
        return result

    references = _build_reference_context(user_id)
    if not references["category_map"]:
        result.errors.append(TransactionImportError(None, t("errors.create_category_first")))
        return result

    for index, raw_row in enumerate(rows, start=2):
        if _is_empty_row(raw_row):
            continue

        try:
            payload = _parse_import_row(raw_row, references)
        except ValueError as exc:
            result.skipped_count += 1
            result.errors.append(TransactionImportError(index, str(exc)))
            continue

        db.session.add(Transactions(user_id=user_id, **payload))
        result.imported_count += 1

    if not result.imported_count and not result.skipped_count and not result.errors:
        result.errors.append(TransactionImportError(None, t("errors.csv_no_rows")))
        return result

    try:
        if result.imported_count:
            db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        processed_count = result.imported_count + result.skipped_count
        result.imported_count = 0
        result.skipped_count = processed_count
        result.errors.append(TransactionImportError(None, t("errors.csv_import_failed")))

    return result


def _read_csv_text(file_storage: FileStorage) -> str:
    data = file_storage.stream.read(MAX_IMPORT_BYTES + 1)
    if len(data) > MAX_IMPORT_BYTES:
        raise ValueError(t("errors.csv_file_too_large"))
    if not data or not data.strip():
        raise ValueError(t("errors.csv_empty_file"))

    for encoding in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue

    raise ValueError(t("errors.csv_invalid_encoding"))


def _read_csv_rows(text: str) -> tuple[list[dict[str, str]], list[str]]:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel

    stream = io.StringIO(text, newline="")
    reader = csv.DictReader(stream, dialect=dialect)
    if not reader.fieldnames:
        raise ValueError(t("errors.csv_header_required"))

    normalized_fieldnames = [_canonical_header(header) for header in reader.fieldnames]
    rows = [_normalize_row(row) for row in reader]
    return rows, [header for header in normalized_fieldnames if header]


def _validate_headers(fieldnames: list[str]) -> None:
    available = set(fieldnames)
    missing = sorted(REQUIRED_COLUMNS - available)
    if missing:
        raise ValueError(t("errors.csv_missing_columns", columns=", ".join(missing)))


def _canonical_header(header: str | None) -> str | None:
    normalized = re.sub(r"[\s\-]+", "_", (header or "").strip().lower().lstrip("\ufeff"))
    normalized = re.sub(r"[^a-z0-9_]", "", normalized)
    return HEADER_ALIASES.get(normalized)


def _normalize_row(row: dict[str, str]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for header, value in row.items():
        canonical = _canonical_header(header)
        if canonical is None:
            continue
        text_value = "" if value is None else str(value).strip()
        if canonical not in normalized or text_value:
            normalized[canonical] = text_value
    return normalized


def _is_empty_row(row: dict[str, str]) -> bool:
    return not any((value or "").strip() for value in row.values())


def _build_reference_context(user_id: int) -> dict:
    categories, accounts, category_map, account_map = load_transaction_reference_data(user_id)
    categories_by_name = {
        _lookup_key(category.get("name")): category
        for category in categories
        if category.get("name")
    }
    accounts_by_name = {
        _lookup_key(account.get("name")): account
        for account in accounts
        if account.get("name")
    }
    return {
        "category_map": category_map,
        "account_map": account_map,
        "categories_by_name": categories_by_name,
        "accounts_by_name": accounts_by_name,
    }


def _lookup_key(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).casefold()


def _parse_import_row(row: dict[str, str], references: dict) -> dict:
    amount = _parse_amount(row.get("amount"))
    if amount == 0:
        raise ValueError(t("errors.amount_positive"))

    type_ = _parse_type(row.get("type"))
    category_id = _resolve_category_id(row.get("category"), type_, references)
    account_id = _resolve_account_id(row.get("account"), references)
    currency_code = _parse_currency(row.get("currency"), account_id, references)

    return {
        "amount": float(abs(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "date": _parse_datetime(row.get("date"), row.get("time")),
        "description": (row.get("description") or "").strip()[:255] or None,
        "category_id": category_id,
        "type": type_,
        "account_id": account_id,
        "currency_code": currency_code,
    }


def _parse_amount(value: str | None) -> Decimal:
    text = (value or "").strip()
    if not text:
        raise ValueError(t("errors.amount_number"))

    negative_by_parentheses = text.startswith("(") and text.endswith(")")
    text = text.replace("\u00a0", " ").replace(" ", "")
    text = re.sub(r"[^0-9,.\-]", "", text)
    if negative_by_parentheses and not text.startswith("-"):
        text = f"-{text}"

    if "," in text and "." in text:
        decimal_separator = "," if text.rfind(",") > text.rfind(".") else "."
        thousands_separator = "." if decimal_separator == "," else ","
        text = text.replace(thousands_separator, "")
        text = text.replace(decimal_separator, ".")
    elif "," in text:
        if text.count(",") == 1:
            text = text.replace(",", ".")
        else:
            text = text.replace(",", "")

    try:
        return Decimal(text)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(t("errors.amount_number")) from exc


def _parse_type(value: str | None) -> str:
    normalized = _lookup_key(value)
    type_ = TYPE_ALIASES.get(normalized, normalized)
    if type_ not in TRANSACTION_TYPES:
        raise ValueError(t("errors.transaction_type"))
    return type_


def _resolve_category_id(value: str | None, type_: str, references: dict) -> int:
    text = (value or "").strip()
    if not text:
        raise ValueError(t("errors.csv_category_required"))

    category = None
    if text.isdigit():
        category = references["category_map"].get(int(text))
    if category is None:
        category = references["categories_by_name"].get(_lookup_key(text))

    if category is None:
        raise ValueError(t("errors.csv_category_unknown", value=text))
    if (category.get("type") or "").strip().lower() != type_:
        raise ValueError(t("errors.category_type_mismatch"))
    return int(category["id"])


def _resolve_account_id(value: str | None, references: dict) -> int | None:
    text = (value or "").strip()
    if not text:
        return None

    account = None
    if text.isdigit():
        account = references["account_map"].get(int(text))
    if account is None:
        account = references["accounts_by_name"].get(_lookup_key(text))

    if account is None:
        raise ValueError(t("errors.csv_account_unknown", value=text))
    return int(account["id"])


def _parse_currency(value: str | None, account_id: int | None, references: dict) -> str:
    currency_code = (value or "").strip().upper()
    if not currency_code and account_id is not None:
        currency_code = str(references["account_map"][account_id].get("currency_code") or "").strip().upper()
    if not currency_code:
        currency_code = "UAH"
    if len(currency_code) != 3 or not currency_code.isalpha():
        raise ValueError(t("errors.currency_code"))
    return currency_code


def _parse_datetime(date_value: str | None, time_value: str | None) -> datetime:
    date_text = (date_value or "").strip()
    time_text = (time_value or "").strip()
    if not date_text:
        raise ValueError(t("errors.date_required"))

    if time_text:
        for date_format in DATE_FORMATS:
            for time_format in TIME_FORMATS:
                try:
                    return datetime.strptime(f"{date_text} {time_text}", f"{date_format} {time_format}")
                except ValueError:
                    continue
        raise ValueError(t("errors.time_format"))

    for date_time_format in DATE_TIME_FORMATS:
        try:
            return datetime.strptime(date_text, date_time_format)
        except ValueError:
            continue

    for date_format in DATE_FORMATS:
        try:
            return datetime.combine(datetime.strptime(date_text, date_format).date(), datetime.min.time())
        except ValueError:
            continue

    raise ValueError(t("errors.date_format"))
