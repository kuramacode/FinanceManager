"""Strict document validation and ownership checks for every write."""
import re
from datetime import date, timedelta
from sqlalchemy.exc import IntegrityError
from app.models import db, Accounts, Categories, Currency, DashboardLayout, DashboardPreferences
from app.services.preferences_service import get_preferences, local_now
from .registry import REGISTRY, PRESETS, SCHEMA_VERSION, preset_widgets


class DashboardError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def object_only(value, keys):
    if not isinstance(value, dict) or set(value) - set(keys):
        raise DashboardError('Invalid or unknown configuration fields.')
    return value


def integer(value, low, high, field):
    if type(value) is not int or not low <= value <= high:
        raise DashboardError(f'{field} must be an integer between {low} and {high}.')
    return value


def choice(value, options, field):
    if not isinstance(value, str) or value not in options:
        raise DashboardError(f'Invalid {field}.')
    return value


def text_value(value, maximum, field, empty=False):
    if not isinstance(value, str) or len(value.strip()) > maximum or (not empty and not value.strip()):
        raise DashboardError(f'{field} must contain {1 if not empty else 0}–{maximum} characters.')
    return value.strip()


def owned_layout(user_id, layout_id):
    row = DashboardLayout.query.filter_by(id=layout_id, user_id=user_id).first()
    if row is None:
        raise DashboardError('Workspace not found.', 404)
    return row


def filters_for(user_id, value):
    value = object_only(value, ('period', 'start', 'end', 'accounts', 'categories', 'types',
                                'currency', 'comparison', 'compare_start', 'compare_end'))
    result = dict(period='30d', accounts=[], categories=[], types=[],
                  currency=get_preferences()['primary_currency'], comparison='previous')
    result.update(value)
    choice(result['period'], ('7d', '30d', '90d', '180d', 'year', 'all', 'custom'), 'period')
    choice(result['comparison'], ('none', 'previous', 'year', 'custom'), 'comparison')
    for field, model in (('accounts', Accounts), ('categories', Categories)):
        ids = result[field]
        if not isinstance(ids, list) or len(ids) > 200 or any(type(i) is not int or i <= 0 for i in ids):
            raise DashboardError(f'Invalid {field}.')
        result[field] = sorted(set(ids))
        if ids and model.query.filter(model.user_id == user_id, model.id.in_(ids)).count() != len(set(ids)):
            raise DashboardError(f'Unavailable {field}.')
    if not isinstance(result['types'], list) or len(result['types']) > 3:
        raise DashboardError('Invalid transaction types.')
    result['types'] = sorted(set(choice(v, ('income', 'expense', 'transfer'), 'transaction type') for v in result['types']))
    currency = result['currency']
    if not isinstance(currency, str) or not re.fullmatch('[A-Z]{3}', currency):
        raise DashboardError('Invalid display currency.')
    if currency not in ('UAH', get_preferences()['primary_currency']) and not Currency.query.filter_by(code=currency).first():
        # Legacy account/transaction currencies may predate the currency dictionary.
        from app.models import Transactions
        if not Accounts.query.filter_by(user_id=user_id, currency_code=currency).first() and not Transactions.query.filter_by(user_id=user_id, currency_code=currency).first():
            raise DashboardError('Unavailable display currency.')
    for prefix, required in (('', result['period'] == 'custom'), ('compare_', result['comparison'] == 'custom')):
        for field in (prefix + 'start', prefix + 'end'):
            raw = result.get(field)
            if not raw and not required:
                result.pop(field, None)
                continue
            try:
                if not isinstance(raw, str) or len(raw) != 10:
                    raise ValueError()
                date.fromisoformat(raw)
            except (TypeError, ValueError):
                raise DashboardError(f'Invalid {field} date.') from None
        if required:
            start, end = date.fromisoformat(result[prefix+'start']), date.fromisoformat(result[prefix+'end'])
            if start > end or (end - start).days > 3660 or start.year < 1900 or end.year > 2200:
                raise DashboardError('Date ranges must be ordered and span at most 10 years (1900–2200).')
    return result


def date_ranges(filters, earliest=None):
    today = local_now().date()
    end = today
    period = filters['period']
    if period == 'custom':
        start, end = date.fromisoformat(filters['start']), date.fromisoformat(filters['end'])
    elif period == 'year':
        start = date(today.year, 1, 1)
    elif period == 'all':
        start = max(earliest or today, today - timedelta(days=3660))
        start = min(start, today)
    else:
        start = today - timedelta(days=int(period[:-1]) - 1)
    length = (end - start).days + 1
    if filters['comparison'] == 'custom':
        previous_start = date.fromisoformat(filters['compare_start'])
        previous_end = date.fromisoformat(filters['compare_end'])
    elif filters['comparison'] == 'year':
        def prior_year(day):
            try:
                return day.replace(year=day.year-1)
            except ValueError:
                return day.replace(year=day.year-1, day=28)
        previous_start, previous_end = prior_year(start), prior_year(end)
    else:
        previous_start, previous_end = start - timedelta(days=length), start - timedelta(days=1)
    return start, end, previous_start, previous_end


def validate_document(user_id, data):
    object_only(data, ('schema_version', 'revision', 'name', 'preset', 'widgets', 'filters'))
    if type(data.get('schema_version')) is not int or data['schema_version'] != SCHEMA_VERSION:
        raise DashboardError('Unsupported workspace schema. Reload before editing.', 409)
    name = text_value(data.get('name'), 80, 'Name')
    preset = choice(data.get('preset', 'custom'), PRESETS, 'preset')
    widgets = data.get('widgets')
    if not isinstance(widgets, list) or len(widgets) > 48:
        raise DashboardError('A workspace supports up to 48 widgets.')
    result, ids, occupied = [], set(), set()
    for raw in widgets:
        object_only(raw, ('id', 'type', 'title', 'x', 'y', 'w', 'h', 'hidden', 'pinned', 'config'))
        kind = choice(raw.get('type'), REGISTRY, 'widget type')
        definition = REGISTRY[kind]
        item = dict(raw)
        ident = item.get('id')
        if not isinstance(ident, str) or not re.fullmatch('[a-zA-Z0-9_-]{1,64}', ident) or ident in ids:
            raise DashboardError('Widget identifiers must be unique.')
        ids.add(ident)
        item['title'] = text_value(item.get('title', ''), 80, 'Widget title', empty=True)
        for field, low, high in (('w', definition['min_w'], definition['max_w']),
                                 ('h', definition['min_h'], definition['max_h']), ('x', 0, 11), ('y', 0, 1000)):
            integer(item.get(field), low, high, field)
        if item['x'] + item['w'] > 12:
            raise DashboardError('Widget extends beyond the grid.')
        for field in ('hidden', 'pinned'):
            if type(item.get(field)) is not bool:
                raise DashboardError(f'{field} must be boolean.')
        cells = {(x, y) for x in range(item['x'], item['x'] + item['w']) for y in range(item['y'], item['y'] + item['h'])}
        if not item['hidden']:
            if cells & occupied:
                raise DashboardError('Widgets must not overlap.')
            occupied.update(cells)
        config = dict(object_only(item.get('config'), ('chart', 'global_filters', 'filters', 'interval', 'palette',
            'legend', 'labels', 'average', 'compare', 'cumulative', 'percent', 'compact', 'animation', 'hidden_series')))
        choice(config.get('chart'), definition['charts'], 'chart')
        choice(config.get('interval'), ('day', 'week', 'month', 'quarter', 'year'), 'interval')
        choice(config.get('palette'), ('ledger', 'accessible', 'mono'), 'palette')
        for field in ('global_filters', 'legend', 'labels', 'average', 'compare', 'cumulative', 'percent', 'compact', 'animation'):
            if type(config.get(field)) is not bool:
                raise DashboardError(f'{field} must be boolean.')
        hidden = config.get('hidden_series')
        if not isinstance(hidden, list) or len(hidden) > 200 or any(not isinstance(v, str) or len(v) > 160 for v in hidden):
            raise DashboardError('Invalid series visibility.')
        config['filters'] = filters_for(user_id, config.get('filters', {})) if not config['global_filters'] else {}
        item['config'] = config
        result.append(item)
    return dict(name=name, preset=preset, widgets=result, filters=filters_for(user_id, data.get('filters', {})))


def serialize(row):
    return {field: getattr(row, field) for field in ('id', 'name', 'preset', 'schema_version', 'revision', 'widgets', 'filters')}


def ensure_workspace(user_id):
    # Two tabs can initialize the same new account simultaneously. The preference
    # primary key arbitrates the race; retry against the winner's committed layout.
    try:
        return _ensure_workspace(user_id)
    except IntegrityError:
        db.session.rollback()
        if db.session.get(DashboardPreferences, user_id) is None:
            raise
        return _ensure_workspace(user_id)


def _ensure_workspace(user_id):
    prefs = db.session.get(DashboardPreferences, user_id)
    if prefs is None:
        prefs = DashboardPreferences(user_id=user_id)
        db.session.add(prefs)
    layouts = DashboardLayout.query.filter_by(user_id=user_id).order_by(DashboardLayout.id).all()
    if not layouts:
        row = DashboardLayout(user_id=user_id, name='Overview', preset='overview',
                              widgets=preset_widgets('overview'), filters=filters_for(user_id, {}))
        db.session.add(row)
        db.session.flush()
        layouts = [row]
    valid = {row.id for row in layouts}
    if prefs.default_layout_id not in valid:
        prefs.default_layout_id = layouts[0].id
    if prefs.active_layout_id not in valid:
        prefs.active_layout_id = prefs.default_layout_id
    db.session.commit()
    return layouts, prefs
