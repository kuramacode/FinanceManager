from __future__ import annotations

from calendar import Calendar, monthrange
from collections import defaultdict
from datetime import date
from typing import Protocol

from app.services.preferences_service import get_preferences, format_money, format_user_date
from app.i18n import format_month, format_short_date, get_current_language, translate as t


VALID_LAYOUTS = ("classic", "analytics", "minimal")
_CURRENCY_SYMBOLS = {"UAH": "₴", "USD": "$", "EUR": "€"}

_WEEKDAY_LABELS = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "uk": ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"],
}

_WEEKDAY_WIDE = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "uk": ["Понеділок", "Вівторок", "Середа", "Четвер", "Пʼятниця", "Субота", "Неділя"],
}


class ExpenseCalendarSource(Protocol):
    def get_snapshot(self, *, user_id: int | None, month_start: date, month_end: date) -> dict:
        """Returns calendar records plus planned items for the requested month."""


class MockExpenseCalendarSource:
    def get_snapshot(self, *, user_id: int | None, month_start: date, month_end: date) -> dict:
        del user_id

        records = []
        for item in self._record_seed():
            if item["day"] > month_end.day:
                continue
            records.append(
                {
                    **item,
                    "date": month_start.replace(day=item["day"]),
                    "is_planned": False,
                    "entry_type": "actual",
                }
            )

        planned = []
        for item in self._planned_seed():
            if item["day"] > month_end.day:
                continue
            planned.append(
                {
                    **item,
                    "date": month_start.replace(day=item["day"]),
                    "is_planned": True,
                    "entry_type": "planned",
                }
            )

        return {
            "currency": "UAH",
            "records": records,
            "planned": planned,
        }

    @staticmethod
    def _record_seed() -> list[dict]:
        return [
            {
                "day": 2,
                "amount": 18500.0,
                "category": "Rent",
                "emoji": "🏠",
                "merchant": "Oak Street",
                "note": "Monthly apartment payment",
                "time_label": "09:10",
                "channel": "Bank transfer",
                "recurring": True,
            },
            {
                "day": 3,
                "amount": 1460.0,
                "category": "Groceries",
                "emoji": "🛒",
                "merchant": "Silpo",
                "note": "Weekly refill",
                "time_label": "18:20",
                "channel": "Debit card",
                "recurring": False,
            },
            {
                "day": 4,
                "amount": 165.0,
                "category": "Coffee",
                "emoji": "☕",
                "merchant": "Takava",
                "note": "Coffee with team",
                "time_label": "10:35",
                "channel": "Wallet",
                "recurring": False,
            },
            {
                "day": 5,
                "amount": 420.0,
                "category": "Transport",
                "emoji": "🚇",
                "merchant": "Uklon",
                "note": "Airport pickup",
                "time_label": "21:05",
                "channel": "Debit card",
                "recurring": False,
            },
            {
                "day": 6,
                "amount": 890.0,
                "category": "Dining",
                "emoji": "🍜",
                "merchant": "Bao",
                "note": "Dinner with friends",
                "time_label": "20:18",
                "channel": "Debit card",
                "recurring": False,
            },
            {
                "day": 8,
                "amount": 1299.0,
                "category": "Health",
                "emoji": "💊",
                "merchant": "Apteka DS",
                "note": "Vitamins and allergy meds",
                "time_label": "13:05",
                "channel": "Debit card",
                "recurring": False,
            },
            {
                "day": 9,
                "amount": 240.0,
                "category": "Coffee",
                "emoji": "☕",
                "merchant": "One Love",
                "note": "Two coffee runs",
                "time_label": "15:00",
                "channel": "Wallet",
                "recurring": False,
            },
            {
                "day": 10,
                "amount": 499.0,
                "category": "Subscriptions",
                "emoji": "🧾",
                "merchant": "Figma",
                "note": "Team plan renewal",
                "time_label": "08:15",
                "channel": "Card on file",
                "recurring": True,
            },
            {
                "day": 11,
                "amount": 780.0,
                "category": "Groceries",
                "emoji": "🛒",
                "merchant": "ATB",
                "note": "Midweek essentials",
                "time_label": "19:42",
                "channel": "Debit card",
                "recurring": False,
            },
            {
                "day": 12,
                "amount": 2650.0,
                "category": "Family",
                "emoji": "🎁",
                "merchant": "Rozetka",
                "note": "Birthday gift and delivery",
                "time_label": "12:20",
                "channel": "Credit card",
                "recurring": False,
            },
            {
                "day": 14,
                "amount": 350.0,
                "category": "Transport",
                "emoji": "🚇",
                "merchant": "Bolt",
                "note": "Weekend rides",
                "time_label": "23:05",
                "channel": "Debit card",
                "recurring": False,
            },
            {
                "day": 15,
                "amount": 920.0,
                "category": "Dining",
                "emoji": "🍜",
                "merchant": "Mushlya",
                "note": "Lunch near office",
                "time_label": "14:10",
                "channel": "Debit card",
                "recurring": False,
            },
            {
                "day": 16,
                "amount": 610.0,
                "category": "Home",
                "emoji": "🪴",
                "merchant": "Epicentr",
                "note": "Kitchen supplies",
                "time_label": "17:35",
                "channel": "Debit card",
                "recurring": False,
            },
            {
                "day": 18,
                "amount": 340.0,
                "category": "Coffee",
                "emoji": "☕",
                "merchant": "Blur Coffee",
                "note": "Client catch-up",
                "time_label": "11:25",
                "channel": "Wallet",
                "recurring": False,
            },
            {
                "day": 19,
                "amount": 1540.0,
                "category": "Utilities",
                "emoji": "💡",
                "merchant": "Kyiv Energy",
                "note": "Electricity and water",
                "time_label": "08:50",
                "channel": "Bank transfer",
                "recurring": True,
            },
            {
                "day": 21,
                "amount": 1720.0,
                "category": "Groceries",
                "emoji": "🛒",
                "merchant": "Novus",
                "note": "Weekend stock-up",
                "time_label": "17:48",
                "channel": "Debit card",
                "recurring": False,
            },
            {
                "day": 22,
                "amount": 540.0,
                "category": "Pets",
                "emoji": "🐾",
                "merchant": "MasterZoo",
                "note": "Food and litter",
                "time_label": "16:18",
                "channel": "Debit card",
                "recurring": False,
            },
            {
                "day": 23,
                "amount": 1160.0,
                "category": "Health",
                "emoji": "💊",
                "merchant": "Dobrobut",
                "note": "Follow-up appointment",
                "time_label": "09:30",
                "channel": "Debit card",
                "recurring": False,
            },
            {
                "day": 25,
                "amount": 799.0,
                "category": "Subscriptions",
                "emoji": "🧾",
                "merchant": "YouTube Premium",
                "note": "Family subscription",
                "time_label": "07:40",
                "channel": "Card on file",
                "recurring": True,
            },
            {
                "day": 26,
                "amount": 680.0,
                "category": "Dining",
                "emoji": "🍜",
                "merchant": "Dogs & Tails",
                "note": "Friday dinner",
                "time_label": "19:55",
                "channel": "Debit card",
                "recurring": False,
            },
            {
                "day": 27,
                "amount": 320.0,
                "category": "Transport",
                "emoji": "🚇",
                "merchant": "Metro",
                "note": "Top-up and late ride",
                "time_label": "22:05",
                "channel": "Wallet",
                "recurring": False,
            },
            {
                "day": 29,
                "amount": 1100.0,
                "category": "Home",
                "emoji": "🪴",
                "merchant": "Jysk",
                "note": "Storage boxes",
                "time_label": "18:02",
                "channel": "Credit card",
                "recurring": False,
            },
        ]

    @staticmethod
    def _planned_seed() -> list[dict]:
        return [
            {
                "day": 19,
                "title": "Internet provider renewal",
                "amount": 450.0,
                "emoji": "📅",
                "category": "Utilities",
                "note": "Expected monthly charge",
                "recurring": True,
            },
            {
                "day": 24,
                "title": "Gym renewal",
                "amount": 950.0,
                "emoji": "🏋️",
                "category": "Health",
                "note": "Expected auto-charge",
                "recurring": True,
            },
            {
                "day": 28,
                "title": "Cloud storage",
                "amount": 129.0,
                "emoji": "☁️",
                "category": "Subscriptions",
                "note": "Small fixed monthly expense",
                "recurring": True,
            },
            {
                "day": 30,
                "title": "Weekend market",
                "amount": 700.0,
                "emoji": "🥬",
                "category": "Groceries",
                "note": "Typical month-end produce run",
                "recurring": False,
            },
        ]


def build_expense_calendar_view(
    *,
    layout: str | None,
    user_id: int | None = None,
    month_value: date | None = None,
    source: ExpenseCalendarSource | None = None,
) -> dict:
    active_layout = _normalize_layout(layout)
    month_start = _month_start(month_value or date.today())
    month_end = month_start.replace(day=monthrange(month_start.year, month_start.month)[1])
    today = date.today()

    snapshot = (source or MockExpenseCalendarSource()).get_snapshot(
        user_id=user_id,
        month_start=month_start,
        month_end=month_end,
    )

    currency = (snapshot.get("currency") or "UAH").strip().upper()
    records = list(snapshot.get("records") or [])
    planned_items = sorted(snapshot.get("planned") or [], key=lambda item: item["date"])

    day_records: dict[date, list[dict]] = defaultdict(list)
    day_planned_records: dict[date, list[dict]] = defaultdict(list)
    category_totals: dict[str, float] = defaultdict(float)
    for record in records:
        day_records[record["date"]].append(record)
        category_totals[record["category"]] += float(record["amount"] or 0.0)
    for planned_item in planned_items:
        day_planned_records[planned_item["date"]].append(planned_item)

    day_totals = {
        current_day: round(sum(float(item["amount"] or 0.0) for item in items), 2)
        for current_day, items in day_records.items()
    }
    planned_day_totals = {
        current_day: round(sum(float(item["amount"] or 0.0) for item in items), 2)
        for current_day, items in day_planned_records.items()
    }
    max_total = max(day_totals.values(), default=0.0)
    total_spend = round(sum(day_totals.values()), 2)
    active_days = len(day_totals)
    no_spend_days = max(month_end.day - active_days, 0)
    average_active_day = round(total_spend / active_days, 2) if active_days else 0.0
    busiest_day = max(day_totals.items(), key=lambda item: item[1], default=(None, 0.0))
    top_category_name = max(category_totals.items(), key=lambda item: item[1], default=("", 0.0))[0]

    weeks = _build_weeks(
        month_start=month_start,
        day_records=day_records,
        day_planned_records=day_planned_records,
        day_totals=day_totals,
        planned_day_totals=planned_day_totals,
        max_total=max_total,
        currency=currency,
        today=today,
    )
    weekly_totals = _build_weekly_totals(weeks=weeks, currency=currency)
    category_breakdown = _build_category_breakdown(
        category_totals=category_totals,
        records=records,
        total_spend=total_spend,
        currency=currency,
    )
    activity_stream = _build_activity_stream(records=records, currency=currency)
    focus_days = _build_focus_days(day_records=day_records, day_totals=day_totals, currency=currency)
    insight_tiles = _build_insights(records=records, total_spend=total_spend, currency=currency)

    return {
        "active_layout": active_layout,
        "layout_options": [
            {
                "key": "classic",
                "label": t("expense_calendar.layouts.classic"),
                "description": t("expense_calendar.layouts.classic_copy"),
            },
            {
                "key": "analytics",
                "label": t("expense_calendar.layouts.analytics"),
                "description": t("expense_calendar.layouts.analytics_copy"),
            },
            {
                "key": "minimal",
                "label": t("expense_calendar.layouts.minimal"),
                "description": t("expense_calendar.layouts.minimal_copy"),
            },
        ],
        "month_label": f"{format_month(month_start.month)} {month_start.year}",
        "currency": currency,
        "summary_cards": [
            {
                "tone": "red",
                "label": t("expense_calendar.total_spend"),
                "value": _format_money(total_spend, currency),
                "sub": t("expense_calendar.total_spend_sub", count=len(records)),
            },
            {
                "tone": "neutral",
                "label": t("expense_calendar.active_days"),
                "value": str(active_days),
                "sub": t("expense_calendar.active_days_sub", quiet=no_spend_days),
            },
            {
                "tone": "green",
                "label": t("expense_calendar.average_day"),
                "value": _format_money(average_active_day, currency),
                "sub": t("expense_calendar.average_day_sub"),
            },
            {
                "tone": "neutral",
                "label": t("expense_calendar.busiest_day"),
                "value": _format_short_label(busiest_day[0]),
                "sub": _format_money(float(busiest_day[1] or 0.0), currency),
            },
        ],
        "top_category": top_category_name or t("common.unknown_category"),
        "calendar": {
            "weekday_labels": _weekday_labels(),
            "weeks": weeks,
            "today_iso": today.isoformat(),
            "day_details": {
                cell["iso"]: cell["detail"]
                for week in weeks
                for cell in week["cells"]
                if cell["is_current_month"]
            },
        },
        "weekly_totals": weekly_totals,
        "category_breakdown": category_breakdown,
        "planned_items": [
            {
                **item,
                "date_label": _format_short_label(item["date"]),
                "amount_text": _format_money(float(item["amount"] or 0.0), currency),
                "is_planned": True,
            }
            for item in planned_items
        ],
        "activity_stream": activity_stream,
        "focus_days": focus_days,
        "insight_tiles": insight_tiles,
        "monthly_notes": [
            t("expense_calendar.mock_note"),
            t("expense_calendar.top_category_note", category=top_category_name or t("common.unknown_category")),
        ],
    }


def _normalize_layout(layout: str | None) -> str:
    selected = (layout or "classic").strip().lower()
    return selected if selected in VALID_LAYOUTS else "classic"


def _month_start(value: date) -> date:
    return value.replace(day=1)


def _format_money(amount: float, currency: str) -> str:
    return format_money(amount, currency)


def _currency_symbol(currency: str) -> str:
    return _CURRENCY_SYMBOLS.get(currency, currency)


def _format_compact_money(amount: float, currency: str) -> str:
    numeric_amount = float(amount or 0.0)
    if numeric_amount >= 1000:
        compact_value = numeric_amount / 1000
        amount_text = f"{compact_value:.1f}".rstrip("0").rstrip(".")
        return f"{amount_text}k\u00a0{_currency_symbol(currency)}"
    if numeric_amount.is_integer():
        return f"{int(numeric_amount)}\u00a0{_currency_symbol(currency)}"
    return f"{numeric_amount:.1f}".rstrip("0").rstrip(".") + f"\u00a0{_currency_symbol(currency)}"


def _format_short_label(value: date | None) -> str:
    if value is None:
        return t("common.unknown_date")
    return format_user_date(value)


def _entry_title(item: dict | None) -> str:
    if not item:
        return ""
    return (item.get("merchant") or item.get("title") or item.get("note") or t("common.untitled_transaction")).strip()


def _is_overdue(item: dict, today: date) -> bool:
    item_date = item.get("date")
    return bool(item.get("is_planned") and item_date and item_date < today)


def _build_state_flags(*, has_planned: bool, has_recurring: bool, has_overdue: bool, more_count: int) -> list[dict]:
    flags = []
    if has_planned:
        flags.append({"tone": "planned", "label": t("expense_calendar.planned_short")})
    if has_recurring:
        flags.append({"tone": "recurring", "label": t("expense_calendar.recurring_short")})
    if has_overdue:
        flags.append({"tone": "overdue", "label": t("expense_calendar.overdue_short")})
    if more_count:
        flags.append({"tone": "more", "label": t("expense_calendar.more_items", count=more_count)})
    return flags


def _build_detail_items(*, items: list[dict], currency: str, today: date) -> list[dict]:
    detail_items = []
    for item in items:
        is_planned = bool(item.get("is_planned"))
        is_recurring = bool(item.get("recurring"))
        is_overdue = _is_overdue(item, today)
        meta_parts = []
        if item.get("time_label"):
            meta_parts.append(item["time_label"])
        if item.get("channel"):
            meta_parts.append(item["channel"])
        if item.get("category"):
            meta_parts.append(item["category"])
        detail_items.append(
            {
                "title": _entry_title(item),
                "amount_text": _format_money(float(item["amount"] or 0.0), currency),
                "emoji": item.get("emoji") or "#",
                "category": item.get("category") or t("common.unknown_category"),
                "note": (item.get("note") or "").strip(),
                "time_label": item.get("time_label") or "",
                "channel": item.get("channel") or "",
                "meta_text": " / ".join(meta_parts),
                "is_planned": is_planned,
                "is_recurring": is_recurring,
                "is_overdue": is_overdue,
                "state_flags": _build_state_flags(
                    has_planned=is_planned,
                    has_recurring=is_recurring,
                    has_overdue=is_overdue,
                    more_count=0,
                ),
            }
        )
    return detail_items


def _build_weeks(
    *,
    month_start: date,
    day_records: dict[date, list[dict]],
    day_planned_records: dict[date, list[dict]],
    day_totals: dict[date, float],
    planned_day_totals: dict[date, float],
    max_total: float,
    currency: str,
    today: date,
) -> list[dict]:
    calendar = Calendar(firstweekday=get_preferences()['first_day_of_week'])
    language = get_current_language()
    weekday_names = _WEEKDAY_WIDE.get(language, _WEEKDAY_WIDE["en"])
    weeks = []

    for index, week in enumerate(calendar.monthdatescalendar(month_start.year, month_start.month), start=1):
        cells = []
        week_total = 0.0
        for current_day in week:
            items = sorted(day_records.get(current_day, []), key=lambda item: item["time_label"])
            planned_items = sorted(day_planned_records.get(current_day, []), key=lambda item: item.get("title") or "")
            total = day_totals.get(current_day, 0.0)
            planned_total = planned_day_totals.get(current_day, 0.0)
            preview_item = items[0] if items else planned_items[0] if planned_items else None
            entry_count = len(items) + len(planned_items)
            more_count = max(entry_count - (1 if preview_item else 0), 0)
            has_recurring = any(bool(item.get("recurring")) for item in [*items, *planned_items])
            has_overdue = any(_is_overdue(item, today) for item in planned_items)
            detail_actual_items = _build_detail_items(items=items, currency=currency, today=today)
            detail_planned_items = _build_detail_items(items=planned_items, currency=currency, today=today)
            week_total += total
            cells.append(
                {
                    "iso": current_day.isoformat(),
                    "day": current_day.day,
                    "weekday": weekday_names[current_day.weekday()],
                    "is_current_month": current_day.month == month_start.month,
                    "is_today": current_day == today,
                    "count": len(items),
                    "planned_count": len(planned_items),
                    "total": total,
                    "total_text": _format_money(total, currency) if total else "",
                    "compact_total_text": _format_compact_money(total, currency) if total else "",
                    "planned_total": planned_total,
                    "planned_total_text": _format_money(planned_total, currency) if planned_total else "",
                    "intensity": _intensity_class(total=total, max_total=max_total),
                    "has_actual": bool(items),
                    "has_planned": bool(planned_items),
                    "has_recurring": has_recurring,
                    "has_overdue": has_overdue,
                    "is_planned_only": bool(planned_items and not items),
                    "entry_count": entry_count,
                    "more_count": more_count,
                    "more_text": t("expense_calendar.more_items", count=more_count) if more_count else "",
                    "status_flags": _build_state_flags(
                        has_planned=bool(planned_items),
                        has_recurring=has_recurring,
                        has_overdue=has_overdue,
                        more_count=more_count,
                    ),
                    "items": items,
                    "planned_items": planned_items,
                    "first_item": preview_item,
                    "preview_title": _entry_title(preview_item),
                    "preview_amount_text": _format_money(float(preview_item["amount"] or 0.0), currency) if preview_item else "",
                    "preview_category": (preview_item.get("category") if preview_item else "") or t("common.unknown_category"),
                    "preview_emoji": preview_item.get("emoji") if preview_item else "#",
                    "preview_is_planned": bool(preview_item and preview_item.get("is_planned")),
                    "primary_category": (preview_item.get("category") if preview_item else "") or "",
                    "primary_emoji": preview_item.get("emoji") if preview_item else "",
                    "detail": {
                        "iso": current_day.isoformat(),
                        "day": current_day.day,
                        "date_label": _format_short_label(current_day),
                        "weekday": weekday_names[current_day.weekday()],
                        "actual_total_text": _format_money(total, currency) if total else "",
                        "planned_total_text": _format_money(planned_total, currency) if planned_total else "",
                        "actual_items": detail_actual_items,
                        "planned_items": detail_planned_items,
                        "actual_count": len(detail_actual_items),
                        "planned_count": len(detail_planned_items),
                        "is_current_month": current_day.month == month_start.month,
                    },
                }
            )

        weeks.append(
            {
                "index": index,
                "label": t(
                    "expense_calendar.week_label",
                    start=_format_short_label(week[0]),
                    end=_format_short_label(week[-1]),
                ),
                "total": week_total,
                "total_text": _format_money(week_total, currency),
                "cells": cells,
            }
        )

    return weeks


def _build_weekly_totals(*, weeks: list[dict], currency: str) -> list[dict]:
    max_total = max((float(week["total"] or 0.0) for week in weeks), default=0.0)
    result = []
    for week in weeks:
        total = float(week["total"] or 0.0)
        fill = round((total / max_total) * 100, 1) if max_total else 0.0
        result.append(
            {
                "label": week["label"],
                "total_text": _format_money(total, currency),
                "fill": fill,
            }
        )
    return result


def _build_category_breakdown(
    *,
    category_totals: dict[str, float],
    records: list[dict],
    total_spend: float,
    currency: str,
) -> list[dict]:
    emoji_by_category = {}
    for record in records:
        emoji_by_category.setdefault(record["category"], record["emoji"])

    ordered = sorted(category_totals.items(), key=lambda item: item[1], reverse=True)
    result = []
    for name, total in ordered[:6]:
        share = round((total / total_spend) * 100, 1) if total_spend else 0.0
        result.append(
            {
                "name": name,
                "emoji": emoji_by_category.get(name, "#"),
                "total_text": _format_money(total, currency),
                "share": share,
            }
        )
    return result


def _build_activity_stream(*, records: list[dict], currency: str) -> list[dict]:
    ordered = sorted(records, key=lambda item: (item["date"], item["time_label"]), reverse=True)
    return [
        {
            "date_label": _format_short_label(record["date"]),
            "time_label": record["time_label"],
            "merchant": record["merchant"],
            "category": record["category"],
            "emoji": record["emoji"],
            "amount_text": _format_money(float(record["amount"] or 0.0), currency),
            "note": record["note"],
            "channel": record["channel"],
        }
        for record in ordered[:8]
    ]


def _build_focus_days(
    *,
    day_records: dict[date, list[dict]],
    day_totals: dict[date, float],
    currency: str,
) -> list[dict]:
    ordered_days = sorted(day_totals.items(), key=lambda item: item[1], reverse=True)
    focus_days = []
    for current_day, total in ordered_days[:5]:
        records = day_records.get(current_day, [])
        headline = records[0]["merchant"] if records else t("common.unknown")
        focus_days.append(
            {
                "date_label": _format_short_label(current_day),
                "weekday": _WEEKDAY_WIDE.get(get_current_language(), _WEEKDAY_WIDE["en"])[current_day.weekday()],
                "total_text": _format_money(total, currency),
                "count": len(records),
                "headline": headline,
                "categories": ", ".join(record["category"] for record in records[:3]),
            }
        )
    return focus_days


def _build_insights(*, records: list[dict], total_spend: float, currency: str) -> list[dict]:
    weekday_totals: dict[int, float] = defaultdict(float)
    weekend_total = 0.0
    recurring_total = 0.0

    for record in records:
        amount = float(record["amount"] or 0.0)
        weekday = record["date"].weekday()
        weekday_totals[weekday] += amount
        if weekday >= 5:
            weekend_total += amount
        if record.get("recurring"):
            recurring_total += amount

    busiest_weekday = max(weekday_totals.items(), key=lambda item: item[1], default=(0, 0.0))[0]
    weekend_share = round((weekend_total / total_spend) * 100) if total_spend else 0

    return [
        {
            "label": t("expense_calendar.insight_peak_weekday"),
            "value": _WEEKDAY_WIDE.get(get_current_language(), _WEEKDAY_WIDE["en"])[busiest_weekday],
            "sub": t("expense_calendar.insight_peak_weekday_sub"),
        },
        {
            "label": t("expense_calendar.insight_weekend_share"),
            "value": f"{weekend_share}%",
            "sub": t("expense_calendar.insight_weekend_share_sub"),
        },
        {
            "label": t("expense_calendar.insight_recurring_load"),
            "value": _format_money(recurring_total, currency),
            "sub": t("expense_calendar.insight_recurring_load_sub"),
        },
    ]


def _intensity_class(*, total: float, max_total: float) -> str:
    if total <= 0:
        return "quiet"
    if max_total <= 0:
        return "soft"

    ratio = total / max_total
    if ratio >= 0.82:
        return "peak"
    if ratio >= 0.56:
        return "strong"
    if ratio >= 0.28:
        return "medium"
    return "soft"


def _weekday_labels():
    labels = _WEEKDAY_LABELS.get(get_current_language(), _WEEKDAY_LABELS['en'])
    first = get_preferences()['first_day_of_week']
    return labels[first:] + labels[:first]
