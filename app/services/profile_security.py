import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta

from flask import current_app, g, jsonify, redirect, request, session, url_for
from flask_login import current_user, logout_user
from werkzeug.security import check_password_hash

from app.i18n import translate as t
from app.models import db, SecurityEvent, UserSession


def csrf_token():
    if '_csrf_token' not in session:
        session['_csrf_token'] = secrets.token_urlsafe(32)
    return session['_csrf_token']


def record_event(user_id, kind):
    db.session.add(SecurityEvent(user_id=user_id, kind=kind))


def start_session(user):
    from app.models import DashboardPreferences, DashboardLayout
    dashboard_preferences = db.session.get(DashboardPreferences, user.id)
    if dashboard_preferences and DashboardLayout.query.filter_by(
            id=dashboard_preferences.default_layout_id, user_id=user.id).first():
        dashboard_preferences.active_layout_id = dashboard_preferences.default_layout_id
    token = secrets.token_urlsafe(32)
    session['_ledger_session'] = token
    session['_csrf_token'] = secrets.token_urlsafe(32)
    ua = request.user_agent.string.lower()
    device = ('Mobile' if any(x in ua for x in ('mobile', 'android', 'iphone')) else 'Desktop')
    browser = next((name for key, name in [('edg', 'Edge'), ('firefox', 'Firefox'),
                    ('chrome', 'Chrome'), ('safari', 'Safari')] if key in ua), 'Browser')
    row = UserSession(id=uuid.uuid4().hex, user_id=user.id,
                      token_hash=hashlib.sha256(token.encode()).hexdigest(),
                      device=f'{device} · {browser}', expires_at=datetime.utcnow() + timedelta(days=30))
    db.session.add(row)
    record_event(user.id, 'login')
    db.session.commit()
    return row


def current_session():
    token = session.get('_ledger_session', '')
    if not token or not current_user.is_authenticated:
        return None
    return UserSession.query.filter_by(
        user_id=current_user.id, token_hash=hashlib.sha256(token.encode()).hexdigest()).first()


def verify_password(user, value):
    """Persistent, account-scoped throttling shared by sensitive operations."""
    from app.services.profile_service import ProfileError
    now = datetime.utcnow()
    if user.security_locked_until and user.security_locked_until > now:
        raise ProfileError('rate_limited', status=429)
    if not isinstance(value, str) or len(value) > 1024 or not check_password_hash(user.password, value):
        if user.security_locked_until:
            user.security_failures = 0
            user.security_locked_until = None
        user.security_failures += 1
        if user.security_failures >= 5:
            user.security_locked_until = now + timedelta(minutes=15)
        db.session.commit()
        raise ProfileError('wrong_password', field='current_password', status=400)
    user.security_failures = 0
    user.security_locked_until = None


def register_security(app):
    app.config.setdefault('CSRF_ENABLED', not app.config.get('TESTING', False))
    app.config.setdefault('ENFORCE_SERVER_SESSIONS', True)
    if app.config.get('MAX_CONTENT_LENGTH') is None:
        app.config['MAX_CONTENT_LENGTH'] = 6 * 1024 * 1024
    app.config.setdefault('SESSION_COOKIE_HTTPONLY', True)
    if not app.config.get('SESSION_COOKIE_SAMESITE'):
        app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    app.jinja_env.globals['csrf_token'] = csrf_token

    @app.errorhandler(413)
    def request_too_large(error):
        return jsonify(error=t('profile.image_too_large'), code='too_large', errors={}), 413

    @app.before_request
    def validate_session_and_csrf():
        # Some CLI/test callers keep an application context across requests.
        # Always resolve authentication from this request's signed session.
        g.pop('_login_user', None)
        if current_user.is_authenticated:
            row = current_session()
            if app.config['ENFORCE_SERVER_SESSIONS'] and (
                    not row or row.revoked_at or row.expires_at <= datetime.utcnow()):
                logout_user()
                session.clear()
                if request.path.startswith('/api/'):
                    return jsonify(error=t('profile.session_expired'), code='session_expired', errors={}), 401
                return redirect(url_for('auth.login'))
            if row:
                g.ledger_session = row
                if datetime.utcnow() - row.last_active_at > timedelta(minutes=1):
                    row.last_active_at = datetime.utcnow()
                    db.session.commit()
        if app.config['CSRF_ENABLED'] and request.method in {'POST', 'PUT', 'PATCH', 'DELETE'}:
            supplied = request.headers.get('X-CSRF-Token') or request.form.get('csrf_token', '')
            expected = session.get('_csrf_token', '')
            if not expected or not hmac.compare_digest(str(supplied), expected):
                return jsonify(error=t('profile.csrf'), code='csrf', errors={}), 400

    @app.after_request
    def private_responses(response):
        if current_user.is_authenticated or request.path.startswith('/api/profile'):
            response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response
