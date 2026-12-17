"""On-demand in-app notices from real records; no background/email delivery implied."""
from datetime import timedelta
from app.i18n import translate as t
from app.models import PlannedExpense, SecurityEvent, Transactions
from app.services.preferences_service import get_preferences, local_now, format_money
from app.services.budget_services.budgets import BudgetService
from app.services.financial_summary import converted_total


def current_notifications(user):
    prefs = get_preferences(user)
    now = local_now(user)
    items = []
    if prefs['budget_alerts']:
        for budget in BudgetService().get_budgets(user.id):
            if budget['is_active'] and not budget['conversion_error'] and budget['percent'] >= prefs['budget_threshold']:
                items.append(t('profile.notice_budget', name=budget['name'], percent=budget['percent']))
    if prefs['planned_reminders']:
        for item in PlannedExpense.query.filter_by(user_id=user.id, status='planned').filter(
                PlannedExpense.due_date >= now.date(), PlannedExpense.due_date <= now.date() + timedelta(days=prefs['reminder_days'])):
            items.append(t('profile.notice_planned', name=item.title, date=item.due_date.isoformat()))
    if prefs['large_transactions']:
        for tx in Transactions.query.filter_by(user_id=user.id).filter(Transactions.date >= now - timedelta(days=30)).order_by(Transactions.date.desc()).limit(500):
            value = converted_total([(abs(tx.amount), tx.currency_code)], prefs['primary_currency'])
            if value is not None and value >= prefs['large_transaction_threshold']:
                items.append(t('profile.notice_large', name=tx.description or tx.type, amount=format_money(value, prefs['primary_currency'])))
    if prefs['monthly_reports']:
        from app.content.lead.dashboard_service import get_sum_income, get_sum_expense
        end = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        start = (end - timedelta(days=1)).replace(day=1)
        currency = prefs['primary_currency']
        items.append(t('profile.notice_report', month=start.strftime('%Y-%m'),
                       income=format_money(get_sum_income(user.id, start, end, currency), currency),
                       expense=format_money(get_sum_expense(user.id, start, end, currency), currency)))
    if prefs['security_notifications']:
        for event in SecurityEvent.query.filter_by(user_id=user.id).order_by(SecurityEvent.id.desc()).limit(5):
            items.append(t('profile.event_' + event.kind))
    return items[:50]
