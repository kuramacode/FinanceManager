import csv
import io
import re
import uuid
import warnings
from datetime import datetime
from decimal import Decimal
from zoneinfo import available_timezones

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import func

from app.i18n import translate as t
from app.models import (db, Accounts, Budget, BudgetCategory, Categories, Currency,
                        PlannedExpense, SecurityEvent, Transactions, User, UserSession)
from app.services.preferences_service import DEFAULTS, START_PAGES, get_preferences, local_now
from app.services.accounts import AccountService
from app.services.budget_services.budgets import BudgetService
from app.services.profile_security import record_event


class ProfileError(ValueError):
    def __init__(self, code, field=None, status=400):
        self.code, self.field, self.status = code, field, status
        super().__init__(t('profile.' + code))


def validate_identity(data, user=None):
    result = {}
    for field, limit in [('first_name', 80), ('last_name', 80), ('bio', 300), ('username', 100), ('email', 100)]:
        if field not in data:
            continue
        value = data[field]
        if not isinstance(value, str) or len(value.strip()) > limit or any(ord(c) < 32 for c in value):
            raise ProfileError('invalid_text', field)
        value = value.strip()
        if field == 'username':
            if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{2,99}', value):
                raise ProfileError('invalid_username', field)
        if field == 'email':
            value = value.lower()
            if not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,63}", value):
                raise ProfileError('invalid_email', field)
            local, domain = value.split('@')
            if local.startswith('.') or local.endswith('.') or '..' in local or any(
                    not label or len(label) > 63 or label.startswith('-') or label.endswith('-') for label in domain.split('.')):
                raise ProfileError('invalid_email', field)
        if field in {'username', 'email'}:
            query = User.query.filter(func.lower(getattr(User, field)) == value.lower())
            if user:
                query = query.filter(User.id != user.id)
            if query.first():
                raise ProfileError('already_used', field, 409)
        result[field] = value
    return result


def validate_password(value, confirm):
    if not isinstance(value, str) or not 12 <= len(value) <= 128:
        raise ProfileError('password_quality', 'new_password')
    if len(set(value)) < 6 or value.lower() in {'password1234', 'password12345', 'qwerty1234567'}:
        raise ProfileError('password_quality', 'new_password')
    classes = sum((any(c.islower() for c in value), any(c.isupper() for c in value),
                   any(c.isdigit() for c in value), any(not c.isalnum() for c in value)))
    if classes < 2 and len(value) < 20:
        raise ProfileError('password_quality', 'new_password')
    if value != confirm:
        raise ProfileError('password_mismatch', 'confirm_password')


def update_identity(user, data):
    allowed = {'first_name', 'last_name', 'bio', 'username', 'email'}
    if set(data) - allowed:
        raise ProfileError('invalid_fields')
    values = validate_identity(data, user)
    if 'email' in values and values['email'] != user.email:
        record_event(user.id, 'email_changed')
    for field, value in values.items():
        setattr(user, field, value)
    record_event(user.id, 'profile_updated')


def update_preferences(user, data):
    if set(data) - DEFAULTS.keys():
        raise ProfileError('invalid_fields')
    enums = {'primary_currency': {row.code for row in Currency.query.all()},
             'currency_display': {'symbol', 'code'}, 'number_format': {'en-US', 'uk-UA', 'de-DE'},
             'start_page': set(START_PAGES), 'timezone': available_timezones(),
             'date_format': {'DD.MM.YYYY', 'MM/DD/YYYY', 'YYYY-MM-DD'}, 'language': {'en', 'uk'},
             'theme': {'light', 'dark', 'system'}, 'accent_color': {'green', 'blue', 'violet'}}
    integers = {'first_day_of_week': {0, 6}, 'financial_month_start': set(range(1, 29)),
                'budget_threshold': set(range(1, 101)), 'reminder_days': set(range(0, 31))}
    for key, value in data.items():
        if key in enums and (not isinstance(value, str) or value not in enums[key]):
            raise ProfileError('invalid_choice', key)
        if key in integers and (type(value) is not int or value not in integers[key]):
            raise ProfileError('invalid_choice', key)
        if type(DEFAULTS[key]) is bool and type(value) is not bool:
            raise ProfileError('invalid_choice', key)
        if key == 'large_transaction_threshold':
            if type(value) not in (int, float) or not 0 < value <= 1_000_000_000:
                raise ProfileError('invalid_number', key)
        if key == 'default_account_id' and value is not None:
            if type(value) is not int or not Accounts.query.filter_by(id=value, user_id=user.id, status='active').first():
                raise ProfileError('invalid_account', key)
    user.preferences = {**(user.preferences or {}), **data}


def store_avatar(user, upload):
    if not upload:
        raise ProfileError('invalid_image', 'avatar')
    raw = upload.stream.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise ProfileError('image_too_large', 'avatar', 413)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                if source.format not in {'JPEG', 'PNG', 'WEBP'} or source.width * source.height > 16_000_000:
                    raise ProfileError('invalid_image', 'avatar')
                source.verify()
            with Image.open(io.BytesIO(raw)) as source:
                source.load()
                clean = ImageOps.exif_transpose(source).convert('RGB')
                clean = ImageOps.fit(clean, (256, 256))
                output = io.BytesIO()
                clean.save(output, format='WEBP', quality=85)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ProfileError('invalid_image', 'avatar') from None
    user.avatar = output.getvalue()
    user.avatar_version = uuid.uuid4().hex


def serialize_user(user):
    full_name = ' '.join(filter(None, [user.first_name, user.last_name]))
    initials = ''.join(part[0] for part in full_name.split()[:2]) or user.username[:2]
    return {'username': user.username, 'email': user.email, 'first_name': user.first_name,
            'last_name': user.last_name, 'bio': user.bio, 'full_name': full_name,
            'initials': initials.upper(), 'created_at': user.created_at.isoformat() if user.created_at else None,
            'avatar_url': '/api/profile/avatar?v=' + user.avatar_version if user.avatar_version else None,
            'preferences': get_preferences(user),
            'completion': round(sum(bool(x) for x in [user.first_name, user.last_name, user.email, user.bio, user.avatar_version]) / 5 * 100)}


def overview(user):
    from app.content.lead.dashboard_service import get_sum_income, get_sum_expense
    from app.services.financial_summary import converted_total
    now = local_now(user)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = start.replace(year=start.year + (start.month == 12), month=start.month % 12 + 1)
    prefs = get_preferences(user)
    currency = prefs['primary_currency']
    accounts = AccountService().get_accounts(user.id)
    budgets = BudgetService().get_budgets(user.id)
    return {'currency': currency, 'balance': converted_total([(a['balance'], a['currency_code']) for a in accounts], currency),
            'income': get_sum_income(user.id, start, end, currency), 'expenses': get_sum_expense(user.id, start, end, currency),
            'accounts': len(accounts), 'active_budgets': sum(b['is_active'] for b in budgets),
            'transactions': Transactions.query.filter_by(user_id=user.id).count()}


def export_account(user):
    from app.models import DashboardLayout, DashboardPreferences
    def rows(model):
        return [{c.name: (str(getattr(row, c.name)) if isinstance(getattr(row, c.name), Decimal)
                         else getattr(row, c.name).isoformat() if hasattr(getattr(row, c.name), 'isoformat')
                         else getattr(row, c.name)) for c in model.__table__.columns if c.name != 'user_id'}
                for row in model.query.filter_by(user_id=user.id).order_by(model.id).all()]
    budget_ids = [row.id for row in Budget.query.filter_by(user_id=user.id)]
    category_ids = [row.id for row in Categories.query.filter_by(user_id=user.id)]
    return {'schema_version': 1, 'exported_at': datetime.utcnow().isoformat() + 'Z',
            'profile': serialize_user(user), 'accounts': rows(Accounts), 'transactions': rows(Transactions),
            'dashboard_layouts': rows(DashboardLayout),
            'dashboard_preferences': ({'active_layout_id': dashboard_preferences.active_layout_id,
                                       'default_layout_id': dashboard_preferences.default_layout_id}
                                      if (dashboard_preferences := db.session.get(DashboardPreferences, user.id)) else {}),
            'categories': rows(Categories), 'budgets': rows(Budget), 'planned_expenses': rows(PlannedExpense),
            'budget_categories': [{'budget_id': row.budget_id, 'category_id': row.category_id}
                                  for row in BudgetCategory.query.filter(BudgetCategory.budget_id.in_(budget_ids),
                                                                        BudgetCategory.category_id.in_(category_ids))]}


def export_csv(user):
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    fields = ['id', 'date', 'type', 'amount', 'currency_code', 'description', 'account_id', 'category_id']
    writer.writerow(fields)
    for row in Transactions.query.filter_by(user_id=user.id).order_by(Transactions.id):
        values = []
        for key in fields:
            value = getattr(row, key)
            if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@', '\t', '\r', '\n')):
                value = "'" + value
            values.append(value)
        writer.writerow(values)
    return '\ufeff' + output.getvalue()


def delete_account(user):
    from app.models import DashboardLayout, DashboardPreferences
    uid = user.id
    budgets = db.select(Budget.id).where(Budget.user_id == uid)
    BudgetCategory.query.filter(BudgetCategory.budget_id.in_(budgets)).delete(synchronize_session=False)
    # Child-first deletes keep shared currency/rate dictionaries and other accounts intact.
    for model in (DashboardPreferences, DashboardLayout, Transactions, PlannedExpense, Budget, Accounts, Categories, UserSession, SecurityEvent):
        model.query.filter_by(user_id=uid).delete(synchronize_session=False)
    db.session.execute(db.delete(User).where(User.id == uid))
