from flask import Blueprint, redirect, render_template, request, url_for
from flask_login import login_required

from app.i18n import translate as t
from app.models import db
from app.models.transactions import Transactions
from app.services.transaction_import import format_import_feedback, import_transactions_from_csv
from app.services.transaction_service import (
    TRANSACTION_TYPES,
    load_transaction_reference_data,
    parse_transaction_payload,
)
from app.utils.main_scripts import get_userid, get_username
from app.utils.periods import PERIOD_OPTIONS, apply_period_filter, period_query_params, resolve_period

_transactions = Blueprint("transactions", __name__)


def _normalize_filter(value: str | None) -> str:
    value = (value or "all").strip().lower()
    return value if value in {"all", *TRANSACTION_TYPES} else "all"


def _resolve_transactions_period(period_value: str | None, start: str | None, end: str | None):
    if period_value is None:
        period_value = "custom" if start or end else "all"
    return resolve_period(period_value, start, end)


def _redirect_with_feedback(status: str, message: str, filter_value: str | None = None, period=None):
    params = {
        "status": status,
        "message": message,
    }
    if period is not None:
        params.update(period_query_params(period))

    normalized_filter = _normalize_filter(filter_value)
    if normalized_filter != "all":
        params["filter"] = normalized_filter

    return redirect(url_for("transactions.transactions", **params))


def _normalize_transaction(transaction, category_map: dict[int, dict], account_map: dict[int, dict]):
    category = category_map.get(transaction.category_id, {})
    account = account_map.get(transaction.account_id, {}) if transaction.account_id is not None else {}
    currency_code = (
        (transaction.currency_code or "").strip().upper()
        or str(account.get("currency_code") or "").strip().upper()
        or "UAH"
    )

    return {
        "id": transaction.id,
        "amount": float(transaction.amount or 0.0),
        "date": transaction.date.isoformat(timespec="minutes") if transaction.date else "",
        "description": transaction.description or "",
        "type": (transaction.type or "expense").strip().lower(),
        "category_id": transaction.category_id,
        "category_name": category.get("name") or t("common.unknown_category"),
        "category_emoji": category.get("emoji") or "#",
        "account_id": transaction.account_id,
        "account_name": account.get("name") or "",
        "account_emoji": account.get("emoji") or "",
        "currency_code": currency_code,
    }


def _build_transactions_summary(transactions_data: list[dict]) -> dict:
    income_total = round(
        sum(transaction["amount"] for transaction in transactions_data if transaction["type"] == "income"),
        2,
    )
    expense_total = round(
        sum(transaction["amount"] for transaction in transactions_data if transaction["type"] == "expense"),
        2,
    )
    transfer_total = round(
        sum(transaction["amount"] for transaction in transactions_data if transaction["type"] == "transfer"),
        2,
    )

    return {
        "count": len(transactions_data),
        "income_total": income_total,
        "expense_total": expense_total,
        "transfer_total": transfer_total,
        "net_total": round(income_total - expense_total, 2),
    }


@_transactions.route("/transactions", methods=["GET", "POST"])
@login_required
def transactions():
    user_id = get_userid()

    if request.method == "POST":
        action = (request.form.get("action") or "create").strip().lower()
        return_filter = request.form.get("return_filter")
        return_period = _resolve_transactions_period(
            request.form.get("return_period"),
            request.form.get("return_start"),
            request.form.get("return_end"),
        )

        try:
            if action == "import_csv":
                import_result = import_transactions_from_csv(user_id, request.files.get("csv_file"))
                return _redirect_with_feedback(
                    import_result.status,
                    format_import_feedback(import_result),
                    return_filter,
                    return_period,
                )

            if action == "delete":
                transaction_id = int(request.form.get("transaction_id") or 0)
                transaction = db.session.get(Transactions, transaction_id)
                if transaction is None or transaction.user_id != user_id:
                    raise ValueError(t("errors.transaction_not_found"))

                db.session.delete(transaction)
                db.session.commit()
                return _redirect_with_feedback("success", t("errors.transaction_deleted"), return_filter, return_period)

            if action not in {"create", "update"}:
                raise ValueError(t("errors.unsupported_transaction_action"))

            payload = parse_transaction_payload(user_id, request.form)

            if action == "create":
                transaction = Transactions(user_id=user_id, **payload)
                db.session.add(transaction)
                db.session.commit()
                return _redirect_with_feedback("success", t("errors.transaction_created"), return_filter, return_period)

            transaction_id = int(request.form.get("transaction_id") or 0)
            transaction = db.session.get(Transactions, transaction_id)
            if transaction is None or transaction.user_id != user_id:
                raise ValueError(t("errors.transaction_not_found"))

            for field, value in payload.items():
                setattr(transaction, field, value)

            db.session.commit()
            return _redirect_with_feedback("success", t("errors.transaction_updated"), return_filter, return_period)
        except ValueError as exc:
            db.session.rollback()
            return _redirect_with_feedback("error", str(exc), return_filter, return_period)

    initial_filter = _normalize_filter(request.args.get("filter"))
    period = _resolve_transactions_period(
        request.args.get("period"),
        request.args.get("start"),
        request.args.get("end"),
    )
    feedback_status = (request.args.get("status") or "").strip().lower()
    if feedback_status not in {"success", "error", "warning"}:
        feedback_status = ""
    feedback_message = (request.args.get("message") or "").strip()

    categories, accounts, category_map, account_map = load_transaction_reference_data(user_id)
    query = apply_period_filter(
        Transactions.query.filter_by(user_id=user_id),
        Transactions,
        period,
    )
    transactions_data = [
        _normalize_transaction(transaction, category_map, account_map)
        for transaction in query.order_by(Transactions.date.desc()).all()
    ]
    summary = _build_transactions_summary(transactions_data)

    return render_template(
        "transactions.html",
        transactions_data=transactions_data,
        categories_data=categories,
        accounts_data=accounts,
        summary=summary,
        date_range_label=period.label,
        period=period,
        period_options=PERIOD_OPTIONS,
        initial_filter=initial_filter,
        feedback_status=feedback_status,
        feedback_message=feedback_message,
        username=get_username(),
        userID=user_id,
        active_page="transactions",
    )
