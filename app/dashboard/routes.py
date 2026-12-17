import csv
import io
from datetime import datetime
from flask import Blueprint, jsonify, request, Response, stream_with_context, current_app
from flask_login import current_user, login_required
from sqlalchemy import func
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.exc import SQLAlchemyError
from app.models import db, Accounts, Categories, Currency, Transactions, DashboardLayout, DashboardPreferences
from .configuration import (DashboardError, ensure_workspace, filters_for, integer, object_only,
                            owned_layout, serialize, text_value, validate_document, date_ranges)
from .registry import PRESETS, REGISTRY, SCHEMA_VERSION, preset_widgets
from .analytics import analytics_dataset, filtered_query, in_period, invalidate_cache

dashboard_api = Blueprint('dashboard_api', __name__, url_prefix='/api/dashboard')


@dashboard_api.errorhandler(DashboardError)
def invalid(error):
    db.session.rollback()
    return jsonify(error=str(error)), error.status


@dashboard_api.errorhandler(StaleDataError)
def conflict(error):
    db.session.rollback()
    return jsonify(error='This workspace changed in another tab. Reload before saving.'), 409


@dashboard_api.errorhandler(SQLAlchemyError)
def database_error(error):
    db.session.rollback()
    current_app.logger.exception('Dashboard database operation failed')
    return jsonify(error='Workspace storage is temporarily unavailable. Please retry.'), 503


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise DashboardError('A JSON object is required.')
    return data


@dashboard_api.get('/workspaces')
@login_required
def bootstrap():
    from app.services.preferences_service import get_preferences
    layouts, prefs = ensure_workspace(current_user.id)
    currencies = set(r.code for r in Currency.query)
    currencies.update(r[0] for r in db.session.query(Transactions.currency_code).filter_by(user_id=current_user.id).distinct())
    accounts = [dict(id=r.id, name=r.name, currency=r.currency_code) for r in Accounts.query.filter_by(user_id=current_user.id)]
    currencies.update(r['currency'] for r in accounts)
    return jsonify(schema_version=SCHEMA_VERSION, layouts=[serialize(r) for r in layouts],
        preferences=dict(active_layout_id=prefs.active_layout_id, default_layout_id=prefs.default_layout_id),
        registry=list(REGISTRY.values()), presets=[dict(id=k, name=v[0], widgets=preset_widgets(k)) for k, v in PRESETS.items()],
        accounts=accounts, categories=[dict(id=r.id, name=r.name, type=r.type) for r in Categories.query.filter_by(user_id=current_user.id)],
        currencies=sorted(currencies | {'UAH', get_preferences()['primary_currency']}))


@dashboard_api.post('/workspaces')
@login_required
def create():
    data = object_only(body(), ('name', 'preset', 'duplicate_id'))
    if DashboardLayout.query.filter_by(user_id=current_user.id).count() >= 20:
        raise DashboardError('You can keep up to 20 workspaces.')
    name = text_value(data.get('name'), 80, 'Name')
    if 'duplicate_id' in data:
        source = owned_layout(current_user.id, integer(data['duplicate_id'], 1, 2**31-1, 'Workspace'))
        row = DashboardLayout(user_id=current_user.id, name=name, preset=source.preset,
                              widgets=source.widgets, filters=source.filters)
    else:
        preset = data.get('preset', 'custom')
        if not isinstance(preset, str) or preset not in PRESETS:
            raise DashboardError('Unknown preset.')
        row = DashboardLayout(user_id=current_user.id, name=name, preset=preset,
                              widgets=preset_widgets(preset), filters=filters_for(current_user.id, {}))
    db.session.add(row)
    db.session.flush()
    prefs = db.session.get(DashboardPreferences, current_user.id)
    if prefs is None:
        prefs = DashboardPreferences(user_id=current_user.id, default_layout_id=row.id)
        db.session.add(prefs)
    prefs.active_layout_id = row.id
    db.session.commit()
    return jsonify(serialize(row)), 201


@dashboard_api.put('/workspaces/<int:layout_id>')
@login_required
def update(layout_id):
    row = owned_layout(current_user.id, layout_id)
    data = body()
    if type(data.get('revision')) is not int or data['revision'] != row.revision:
        raise DashboardError('This workspace changed in another tab. Reload before saving.', 409)
    validated = validate_document(current_user.id, data)
    for key, value in validated.items():
        setattr(row, key, value)
    row.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify(serialize(row))


@dashboard_api.delete('/workspaces/<int:layout_id>')
@login_required
def delete(layout_id):
    row = owned_layout(current_user.id, layout_id)
    if DashboardLayout.query.filter_by(user_id=current_user.id).count() <= 1:
        raise DashboardError('Keep at least one workspace.')
    db.session.delete(row)
    db.session.flush()
    ensure_workspace(current_user.id)
    return '', 204


@dashboard_api.patch('/preferences')
@login_required
def preferences():
    data = object_only(body(), ('active_layout_id', 'default_layout_id'))
    _, prefs = ensure_workspace(current_user.id)
    for key, ident in data.items():
        owned_layout(current_user.id, integer(ident, 1, 2**31-1, 'Workspace'))
        setattr(prefs, key, ident)
    db.session.commit()
    return jsonify(active_layout_id=prefs.active_layout_id, default_layout_id=prefs.default_layout_id)


@dashboard_api.post('/analytics')
@login_required
def analytics():
    data = object_only(body(), ('queries',))
    queries = data.get('queries')
    if not isinstance(queries, list) or not 1 <= len(queries) <= 24:
        raise DashboardError('Send between 1 and 24 analytics queries.')
    result = {}
    for item in queries:
        object_only(item, ('key', 'filters'))
        key = text_value(item.get('key'), 80, 'Query key')
        if key in result:
            raise DashboardError('Query keys must be unique.')
        try:
            filters = filters_for(current_user.id, item.get('filters', {}))
            result[key] = dict(data=analytics_dataset(current_user.id, filters))
        except DashboardError as error:
            result[key] = dict(error=str(error))
    return jsonify(results=result)


@dashboard_api.post('/transactions')
@login_required
def transactions():
    data = object_only(body(), ('filters', 'page', 'export'))
    filters = filters_for(current_user.id, data.get('filters', {}))
    query = filtered_query(current_user.id, filters)
    first = query.with_entities(func.min(Transactions.date)).scalar()
    start, end, _, _ = date_ranges(filters, first.date() if first else None)
    query = in_period(query, start, end).order_by(Transactions.date.desc(), Transactions.id.desc())
    if data.get('export') == 'csv':
        def generate():
            buffer = io.StringIO(newline='')
            writer = csv.writer(buffer)
            fields = ('id', 'date', 'type', 'amount', 'currency_code', 'description', 'account_id', 'category_id')
            yield '\ufeff'
            writer.writerow(fields)
            yield buffer.getvalue()
            for row in query.yield_per(500):
                buffer.seek(0)
                buffer.truncate()
                values = []
                for field in fields:
                    value = getattr(row, field)
                    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@', '\t', '\r', '\n')):
                        value = "'" + value
                    values.append(value)
                writer.writerow(values)
                yield buffer.getvalue()
        return Response(stream_with_context(generate()), mimetype='text/csv',
                        headers={'Content-Disposition': 'attachment; filename="ledger-transactions.csv"'})
    page = integer(data.get('page', 1), 1, 1000000, 'Page')
    total = query.count()
    return jsonify(total=total, page=page, pages=max(1, (total+49)//50),
        rows=[dict(id=r.id, date=r.date.isoformat(), type=r.type, amount=str(r.amount), currency=r.currency_code,
                   description=r.description or '', account_id=r.account_id, category_id=r.category_id)
              for r in query.offset((page-1)*50).limit(50)])


def register_dashboard_cache(app):
    @app.after_request
    def expire_on_write(response):
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and response.status_code < 400 and request.path not in (
                '/api/dashboard/analytics', '/api/dashboard/transactions'):
            invalidate_cache()
        return response
