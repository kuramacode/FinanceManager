from __future__ import annotations

import math
from calendar import monthrange
from datetime import date, datetime

from app.cache.rate import RateCache
from app.models.planned_expenses import PlannedExpense
from app.services.accounts import AccountService
from app.services.budget_services.budget_transactions_service import (
    BudgetConversionError,
    sum_transactions_for_budget,
)
from app.services.budget_services.budgets_repo import get_budget_categories_map, get_user_budgets
from app.services.converter import CurrencyConverter


class MonthStateService:
    def __init__(self, *, account_service: AccountService | None = None, converter: CurrencyConverter | None = None):
        self._account_service = account_service or AccountService()
        self._converter = converter or CurrencyConverter(RateCache())

    def get_month_financial_state(
        self,
        user_id: int,
        target_month: str | date | datetime | None = None,
        *,
        today: date | datetime | None = None,
        currency_code: str | None = None,
    ) -> dict:
        effective_today = self._coerce_date(today) or date.today()
        month_anchor = self._resolve_target_month(target_month, effective_today)
        month_start = month_anchor.replace(day=1)
        month_end = month_anchor.replace(day=monthrange(month_anchor.year, month_anchor.month)[1])
        window_start = effective_today if month_start <= effective_today <= month_end else month_start
        days_left = max((month_end - window_start).days + 1, 0)

        planned_expenses = self._load_planned_expenses(user_id, month_start=month_start, month_end=month_end)
        accounts = [account for account in self._account_service.get_accounts(user_id) if (account.get("status") or "").lower() != "closed"]
        target_currency = self._resolve_currency(currency_code, accounts=accounts, planned_expenses=planned_expenses)

        current_balance, skipped_balance_items = self._sum_accounts(accounts, target_currency=target_currency)
        required_expenses = [
            expense
            for expense in planned_expenses
            if expense["is_required"] and expense["status"] == "planned" and expense["due_date"] >= window_start
        ]
        planned_required_expenses, skipped_required_items = self._sum_expenses(
            required_expenses,
            target_currency=target_currency,
        )

        current_run_rate = self._round_amount(current_balance / days_left) if days_left else self._round_amount(current_balance)
        daily_safe_limit = (
            self._round_amount((current_balance - planned_required_expenses) / days_left)
            if days_left
            else self._round_amount(current_balance - planned_required_expenses)
        )
        shortfall_amount = round(max(planned_required_expenses - current_balance, 0.0), 2)

        preview_expenses = required_expenses[:2]
        preview_total, skipped_preview_items = self._sum_expenses(preview_expenses, target_currency=target_currency)
        safe_limit_after_upcoming = (
            self._round_amount((current_balance - preview_total) / days_left)
            if days_left
            else self._round_amount(current_balance - preview_total)
        )

        overspent_categories, skipped_budget_items = self._build_overspent_categories(
            user_id=user_id,
            month_start=month_start,
            month_end=month_end,
        )
        upcoming_expenses, skipped_upcoming_items = self._build_upcoming_expenses(
            planned_expenses=planned_expenses,
            target_currency=target_currency,
            window_start=window_start,
            month_end=month_end,
        )

        has_data = bool(accounts or planned_expenses or get_user_budgets(user_id))
        skipped_items = skipped_balance_items + skipped_required_items + skipped_preview_items + skipped_budget_items + skipped_upcoming_items

        return {
            "has_data": has_data,
            "state": self._resolve_state(daily_safe_limit),
            "days_left": days_left,
            "month_start": month_start,
            "month_end": month_end,
            "target_currency": target_currency,
            "current_balance": round(current_balance, 2),
            "planned_required_expenses": round(planned_required_expenses, 2),
            "current_run_rate": current_run_rate,
            "daily_safe_limit": daily_safe_limit,
            "safe_limit_after_upcoming_payments": safe_limit_after_upcoming,
            "shortfall_amount": shortfall_amount,
            "overspent_categories": overspent_categories,
            "upcoming_expenses": upcoming_expenses,
            "preview_expenses": [
                {
                    "title": expense["title"],
                    "amount": round(expense["converted_amount"], 2),
                }
                for expense in upcoming_expenses
                if expense["is_required"]
            ][:2],
            "has_conversion_gap": bool(skipped_items),
            "skipped_item_count": skipped_items,
        }

    @staticmethod
    def _coerce_date(value: str | date | datetime | None) -> date | None:
        if value is None or value == "":
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        raw_value = str(value).strip()
        if len(raw_value) == 7:
            raw_value = f"{raw_value}-01"
        return date.fromisoformat(raw_value[:10])

    def _resolve_target_month(self, target_month: str | date | datetime | None, fallback: date) -> date:
        resolved = self._coerce_date(target_month)
        return resolved or fallback

    @staticmethod
    def _round_amount(value: float) -> int:
        return int(math.copysign(math.floor(abs(float(value or 0.0)) + 0.5), float(value or 0.0)))

    def _resolve_currency(self, currency_code: str | None, *, accounts: list[dict], planned_expenses: list[dict]) -> str:
        explicit_currency = (currency_code or "").strip().upper()
        if explicit_currency:
            return explicit_currency

        account_currencies = {
            (account.get("currency_code") or "").strip().upper()
            for account in accounts
            if (account.get("currency_code") or "").strip()
        }
        if len(account_currencies) == 1:
            return next(iter(account_currencies))

        planned_currencies = {
            (expense.get("currency_code") or "").strip().upper()
            for expense in planned_expenses
            if (expense.get("currency_code") or "").strip()
        }
        if len(planned_currencies) == 1:
            return next(iter(planned_currencies))

        return "UAH"

    def _convert_amount(self, amount: float, from_currency: str, target_currency: str) -> float:
        normalized_from = (from_currency or target_currency or "UAH").strip().upper()
        normalized_target = (target_currency or "UAH").strip().upper()
        if normalized_from == normalized_target:
            return round(float(amount or 0.0), 2)
        return float(self._converter.convert(normalized_from, normalized_target, float(amount or 0.0))["result"])

    def _sum_accounts(self, accounts: list[dict], *, target_currency: str) -> tuple[float, int]:
        total = 0.0
        skipped = 0
        for account in accounts:
            try:
                total += self._convert_amount(
                    float(account.get("balance") or 0.0),
                    account.get("currency_code") or target_currency,
                    target_currency,
                )
            except Exception:
                skipped += 1
        return round(total, 2), skipped

    def _sum_expenses(self, planned_expenses: list[dict], *, target_currency: str) -> tuple[float, int]:
        total = 0.0
        skipped = 0
        for expense in planned_expenses:
            try:
                total += self._convert_amount(
                    float(expense.get("amount") or 0.0),
                    expense.get("currency_code") or target_currency,
                    target_currency,
                )
            except Exception:
                skipped += 1
        return round(total, 2), skipped

    @staticmethod
    def _resolve_state(daily_safe_limit: int) -> str:
        if daily_safe_limit < 0:
            return "critical"
        if daily_safe_limit <= 200:
            return "warning"
        return "healthy"

    def _load_planned_expenses(self, user_id: int, *, month_start: date, month_end: date) -> list[dict]:
        rows = (
            PlannedExpense.query.filter(
                PlannedExpense.user_id == user_id,
                PlannedExpense.due_date >= month_start,
                PlannedExpense.due_date <= month_end,
                PlannedExpense.status != "paid",
            )
            .order_by(PlannedExpense.due_date.asc(), PlannedExpense.id.asc())
            .all()
        )
        return [
            {
                "id": row.id,
                "title": row.title,
                "amount": round(float(row.amount or 0.0), 2),
                "due_date": row.due_date,
                "category_id": row.category_id,
                "is_required": bool(row.is_required),
                "status": (row.status or "planned").strip().lower(),
                "currency_code": (row.currency_code or "UAH").strip().upper(),
            }
            for row in rows
        ]

    def _build_upcoming_expenses(
        self,
        *,
        planned_expenses: list[dict],
        target_currency: str,
        window_start: date,
        month_end: date,
    ) -> tuple[list[dict], int]:
        items = []
        skipped = 0
        for expense in planned_expenses:
            if expense["status"] != "planned":
                continue
            if expense["due_date"] < window_start or expense["due_date"] > month_end:
                continue
            try:
                converted_amount = self._convert_amount(
                    expense["amount"],
                    expense.get("currency_code") or target_currency,
                    target_currency,
                )
            except Exception:
                skipped += 1
                continue

            items.append(
                {
                    "id": expense["id"],
                    "title": expense["title"],
                    "amount": round(converted_amount, 2),
                    "converted_amount": round(converted_amount, 2),
                    "currency_code": target_currency,
                    "due_date": expense["due_date"],
                    "days_left": max((expense["due_date"] - window_start).days, 0),
                    "is_required": expense["is_required"],
                    "status": expense["status"],
                }
            )

        items.sort(key=lambda item: (item["due_date"], 0 if item["is_required"] else 1, item["title"].lower()))
        return items[:6], skipped

    def _build_overspent_categories(self, *, user_id: int, month_start: date, month_end: date) -> tuple[list[dict], int]:
        budgets = get_user_budgets(user_id)
        category_map = get_budget_categories_map([budget["id"] for budget in budgets])
        overspent = []
        skipped = 0

        for budget in budgets:
            period = self._resolve_budget_period(budget, month_start=month_start, month_end=month_end)
            if period is None:
                continue

            categories = category_map.get(budget["id"], [])
            category_ids = [category["id"] for category in categories]
            if not category_ids:
                continue

            try:
                spent = sum_transactions_for_budget(
                    user_id=user_id,
                    categories=category_ids,
                    date_from=period[0],
                    date_to=period[1],
                    budget_currency_code=budget["currency_code"],
                )
            except BudgetConversionError:
                skipped += 1
                continue

            remaining = round(float(budget["amount_limit"] or 0.0) - float(spent or 0.0), 2)
            if remaining >= 0:
                continue

            category_names = [category["name"] for category in categories if category.get("name")]
            label = category_names[0] if len(category_names) == 1 else budget["name"]
            details = budget["name"] if len(category_names) == 1 else ", ".join(category_names[:3])
            overspent.append(
                {
                    "label": label,
                    "details": details,
                    "overspent_amount": round(abs(remaining), 2),
                    "currency_code": budget["currency_code"],
                    "budget_name": budget["name"],
                }
            )

        overspent.sort(key=lambda item: item["overspent_amount"], reverse=True)
        return overspent[:5], skipped

    @staticmethod
    def _resolve_budget_period(budget: dict, *, month_start: date, month_end: date) -> tuple[date, date] | None:
        start_date = budget.get("start_date")
        end_date = budget.get("end_date")
        period_type = (budget.get("period_type") or "custom").strip().lower()

        if period_type == "custom":
            if start_date is None or end_date is None or end_date < month_start or start_date > month_end:
                return None
            return max(start_date, month_start), min(end_date, month_end)

        if start_date and start_date > month_end:
            return None

        if period_type == "monthly":
            return month_start, month_end

        if period_type == "weekly":
            return month_start, month_end

        return month_start, month_end
