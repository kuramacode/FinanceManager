from datetime import datetime
from zoneinfo import ZoneInfo
from flask import has_request_context
from flask_login import current_user

DEFAULTS = {
    'primary_currency': 'UAH', 'currency_display': 'symbol', 'number_format': 'en-US',
    'first_day_of_week': 0, 'financial_month_start': 1, 'default_account_id': None,
    'start_page': 'dashboard', 'timezone': 'Europe/Kyiv', 'date_format': 'DD.MM.YYYY',
    'language': 'en', 'theme': 'light', 'accent_color': 'green', 'compact_mode': False,
    'reduced_motion': False, 'sidebar_collapsed': False, 'hide_amounts': False,
    'budget_alerts': True, 'budget_threshold': 80, 'monthly_reports': False,
    'large_transactions': False, 'large_transaction_threshold': 10000,
    'security_notifications': True, 'planned_reminders': True, 'reminder_days': 3,
}
START_PAGES = {'dashboard': 'dashboard.dashboard', 'transactions': 'transactions.transactions',
               'accounts': 'accounts.accounts', 'budgets': 'budgets.budgets',
               'analytics': 'analytics.analytics', 'profile': 'profile.index'}


def get_preferences(user=None):
    if user is None and has_request_context() and current_user.is_authenticated:
        user = current_user
    return {**DEFAULTS, **(getattr(user, 'preferences', None) or {})}


def local_now(user=None):
    return datetime.now(ZoneInfo(get_preferences(user)['timezone'])).replace(tzinfo=None)


def format_money(value, currency=None):
    from app.i18n import translate as t
    prefs = get_preferences()
    if prefs['hide_amounts']:
        return '••••'
    if value is None:
        return t('profile.unavailable')
    code = currency or prefs['primary_currency']
    digits = 0 if code == 'JPY' else 2
    number = f'{float(value):,.{digits}f}'
    if prefs['number_format'] == 'uk-UA':
        number = number.replace(',', '\u00a0').replace('.', ',')
    elif prefs['number_format'] == 'de-DE':
        number = number.replace(',', '_').replace('.', ',').replace('_', '.')
    symbols = {'UAH': '₴', 'USD': '$', 'EUR': '€', 'GBP': '£', 'JPY': '¥', 'PLN': 'zł'}
    return f"{number} {symbols.get(code, code) if prefs['currency_display'] == 'symbol' else code}"


def format_user_date(value):
    if not value:
        from app.i18n import translate as t
        return t('profile.unknown_date')
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    formats = {'DD.MM.YYYY': '%d.%m.%Y', 'MM/DD/YYYY': '%m/%d/%Y', 'YYYY-MM-DD': '%Y-%m-%d'}
    return value.strftime(formats[get_preferences()['date_format']])
