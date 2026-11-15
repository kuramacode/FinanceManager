import io
from datetime import datetime
from zoneinfo import available_timezones

from flask import Blueprint, current_app, jsonify, render_template, request, send_file, session
from flask_login import current_user, login_required, logout_user
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.exceptions import HTTPException

from app.i18n import translate as t, set_language_cookie
from app.models import db, Accounts, Currency, SecurityEvent, UserSession
from app.services.preferences_service import get_preferences
from app.services.profile_security import current_session, record_event, verify_password
from app.services.profile_service import (ProfileError, delete_account, export_account, export_csv,
    overview, serialize_user, store_avatar, update_identity, update_preferences, validate_password)

profile = Blueprint('profile', __name__)
SECTIONS = ('overview', 'personal', 'financial', 'appearance', 'security', 'notifications', 'privacy')


def payload():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ProfileError('invalid_fields')
    return data


def commit():
    db.session.commit()


@profile.errorhandler(ProfileError)
def validation_error(exc):
    db.session.rollback()
    return jsonify(error=str(exc), code=exc.code, errors={exc.field: str(exc)} if exc.field else {}), exc.status


@profile.errorhandler(IntegrityError)
def conflict_error(exc):
    db.session.rollback()
    return jsonify(error=t('profile.conflict'), code='conflict', errors={}), 409


@profile.errorhandler(SQLAlchemyError)
def database_error(exc):
    db.session.rollback()
    current_app.logger.error('Profile database operation failed (%s)', type(exc).__name__)
    return jsonify(error=t('profile.server_error'), code='server_error', errors={}), 500


@profile.errorhandler(Exception)
def unexpected_error(exc):
    if isinstance(exc, HTTPException):
        return jsonify(error=t('profile.image_too_large') if exc.code == 413 else t('profile.invalid_fields'),
                       code='http_error', errors={}), exc.code
    db.session.rollback()
    current_app.logger.error('Profile operation failed (%s)', type(exc).__name__)
    return jsonify(error=t('profile.server_error'), code='server_error', errors={}), 500


@profile.route('/profile')
@login_required
def index():
    section = request.args.get('section', 'overview')
    if section not in SECTIONS:
        section = 'overview'
    return render_template('profile/index.html', section=section, sections=SECTIONS,
                           profile_data=serialize_user(current_user),
                           currencies=Currency.query.order_by(Currency.code).all(),
                           timezones=sorted(available_timezones()),
                           profile_accounts=Accounts.query.filter_by(user_id=current_user.id, status='active').all())


@profile.route('/api/profile', methods=['GET', 'PATCH'])
@login_required
def account_profile():
    if request.method == 'PATCH':
        update_identity(current_user, payload())
        commit()
    return jsonify(profile=serialize_user(current_user))


@profile.route('/api/profile/overview')
@login_required
def account_overview():
    return jsonify(summary=overview(current_user))


@profile.route('/api/profile/preferences', methods=['PATCH'])
@login_required
def preferences():
    data = payload()
    update_preferences(current_user, data)
    commit()
    response = jsonify(profile=serialize_user(current_user))
    if 'language' in data:
        set_language_cookie(response, data['language'])
    return response


@profile.route('/api/profile/avatar', methods=['GET', 'POST', 'DELETE'])
@login_required
def avatar():
    if request.method == 'GET':
        if not current_user.avatar:
            raise ProfileError('not_found', status=404)
        return send_file(io.BytesIO(current_user.avatar), mimetype='image/webp',
                         download_name=f'{current_user.avatar_version}.webp', max_age=0)
    if request.method == 'POST':
        store_avatar(current_user, request.files.get('avatar'))
    else:
        current_user.avatar = None
        current_user.avatar_version = None
    commit()
    return jsonify(profile=serialize_user(current_user))


@profile.route('/api/profile/change-password', methods=['POST'])
@login_required
def change_password():
    data = payload()
    verify_password(current_user, data.get('current_password'))
    validate_password(data.get('new_password'), data.get('confirm_password'))
    if check_password_hash(current_user.password, data['new_password']):
        raise ProfileError('password_reused', 'new_password')
    current_user.password = generate_password_hash(data['new_password'])
    row = current_session()
    UserSession.query.filter(UserSession.user_id == current_user.id, UserSession.id != row.id).update(
        {'revoked_at': datetime.utcnow()}, synchronize_session=False)
    record_event(current_user.id, 'password_changed')
    commit()
    return jsonify(message=t('profile.password_changed'))


@profile.route('/api/profile/sessions')
@login_required
def sessions():
    current = current_session()
    rows = UserSession.query.filter_by(user_id=current_user.id, revoked_at=None).filter(
        UserSession.expires_at > datetime.utcnow()).order_by(UserSession.last_active_at.desc()).all()
    return jsonify(sessions=[{'id': row.id, 'device': row.device,
        'last_active_at': row.last_active_at.isoformat() + 'Z',
        'created_at': row.created_at.isoformat() + 'Z', 'current': bool(current and row.id == current.id)} for row in rows])


@profile.route('/api/profile/sessions/<session_id>', methods=['DELETE'])
@login_required
def revoke_session(session_id):
    row = UserSession.query.filter_by(id=session_id, user_id=current_user.id, revoked_at=None).first()
    if not row:
        raise ProfileError('not_found', status=404)
    current = current_session()
    is_current = bool(current and row.id == current.id)
    row.revoked_at = datetime.utcnow()
    record_event(current_user.id, 'session_revoked')
    commit()
    if is_current:
        logout_user()
        session.clear()
    return jsonify(logged_out=is_current)


@profile.route('/api/profile/sessions/revoke-others', methods=['POST'])
@login_required
def revoke_others():
    row = current_session()
    UserSession.query.filter(UserSession.user_id == current_user.id, UserSession.id != row.id,
                             UserSession.revoked_at.is_(None)).update({'revoked_at': datetime.utcnow()}, synchronize_session=False)
    record_event(current_user.id, 'sessions_revoked')
    commit()
    return jsonify(message=t('profile.sessions_revoked'))


@profile.route('/api/profile/events')
@login_required
def events():
    rows = SecurityEvent.query.filter_by(user_id=current_user.id).order_by(SecurityEvent.id.desc()).limit(30).all()
    return jsonify(events=[{'label': t('profile.event_' + row.kind), 'date': row.created_at.isoformat() + 'Z'} for row in rows])


@profile.route('/api/profile/notifications')
@login_required
def notifications():
    from app.services.notification_service import current_notifications
    return jsonify(notifications=current_notifications(current_user))


@profile.route('/api/profile/export')
@login_required
def export():
    kind = request.args.get('format', 'json')
    if kind == 'csv':
        response = current_app.response_class(export_csv(current_user), mimetype='text/csv; charset=utf-8')
    elif kind == 'json':
        response = jsonify(export_account(current_user))
    else:
        raise ProfileError('invalid_choice', 'format')
    response.headers['Content-Disposition'] = f'attachment; filename="ledger-export.{kind}"'
    return response


@profile.route('/api/profile/account', methods=['DELETE'])
@login_required
def remove_account():
    data = payload()
    verify_password(current_user, data.get('current_password'))
    if data.get('confirmation') != 'DELETE':
        raise ProfileError('delete_confirmation', 'confirmation')
    delete_account(current_user)
    commit()
    logout_user()
    session.clear()
    return jsonify(deleted=True)
