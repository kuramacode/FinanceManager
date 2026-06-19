from __future__ import annotations

from datetime import datetime

from app.i18n import translate as t
from app.services.accounts import AccountService
from app.services.category import Category_Service

TRANSACTION_TYPES = {"income", "expense", "transfer"}

account_service = AccountService()
category_service = Category_Service()


def load_transaction_reference_data(user_id: int):
    """Loads categories and accounts visible to the user for transaction forms/imports."""
    categories = category_service.get_categories(user_id)
    accounts = account_service.get_accounts(user_id)

    category_map = {int(category["id"]): category for category in categories}
    account_map = {int(account["id"]): account for account in accounts}

    return categories, accounts, category_map, account_map


def parse_transaction_datetime(date_value: str | None, time_value: str | None) -> datetime:
    """Validates form date/time values and combines them into one datetime."""
    date_value = (date_value or "").strip()
    time_value = (time_value or "").strip()

    if not date_value:
        raise ValueError(t("errors.date_required"))

    try:
        parsed_date = datetime.strptime(date_value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(t("errors.date_format")) from exc

    if time_value:
        try:
            parsed_time = datetime.strptime(time_value, "%H:%M").time()
        except ValueError as exc:
            raise ValueError(t("errors.time_format")) from exc
    else:
        parsed_time = datetime.min.time()

    return datetime.combine(parsed_date, parsed_time)


def parse_transaction_payload(user_id: int, form):
    """Reads and validates transaction form fields using the app's current rules."""
    categories, accounts, category_map, account_map = load_transaction_reference_data(user_id)

    if not categories:
        raise ValueError(t("errors.create_category_first"))

    try:
        amount = float(form.get("amount") or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError(t("errors.amount_number")) from exc

    if amount <= 0:
        raise ValueError(t("errors.amount_positive"))

    description = (form.get("description") or "").strip()
    type_ = (form.get("type") or "").strip().lower()
    if type_ not in TRANSACTION_TYPES:
        raise ValueError(t("errors.transaction_type"))

    try:
        category_id = int(form.get("category_id") or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError(t("errors.valid_category")) from exc

    category = category_map.get(category_id)
    if category is None:
        raise ValueError(t("errors.category_unavailable"))
    if (category.get("type") or "").strip().lower() != type_:
        raise ValueError(t("errors.category_type_mismatch"))

    account_id = None
    account_raw = (form.get("account_id") or "").strip()
    if account_raw:
        try:
            account_id = int(account_raw)
        except ValueError as exc:
            raise ValueError(t("errors.valid_account")) from exc

        if account_id not in account_map:
            raise ValueError(t("errors.account_unavailable"))

    currency_code = (form.get("currency_code") or "").strip().upper()
    if not currency_code and account_id is not None:
        currency_code = str(account_map[account_id].get("currency_code") or "").strip().upper()
    if not currency_code:
        currency_code = "UAH"
    if len(currency_code) != 3 or not currency_code.isalpha():
        raise ValueError(t("errors.currency_code"))

    date_value = parse_transaction_datetime(form.get("date"), form.get("time"))

    return {
        "amount": round(amount, 2),
        "date": date_value,
        "description": description or None,
        "category_id": category_id,
        "type": type_,
        "account_id": account_id,
        "currency_code": currency_code,
    }
