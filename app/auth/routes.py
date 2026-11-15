from flask import Blueprint, render_template, request, url_for, redirect, session
from flask_login import login_user, login_required, logout_user, current_user
from werkzeug.security import check_password_hash
from app.i18n import translate as t
from app.models.user import User

_auth= Blueprint('auth', __name__)

@_auth.route('/login', methods=['GET', 'POST'])
def login():
    """Обробляє маршрут `login`."""
    errors = {}
    form_data = {"username": ""}

    if request.method == 'POST':
        username = (request.form.get('username') or "").strip()
        password = request.form.get('password') or ""
        form_data["username"] = username

        if not username:
            errors["username"] = t("errors.username_required")
        if not password:
            errors["password"] = t("errors.password_required")

        if errors:
            return render_template('login.html', errors=errors, form_data=form_data)

        from sqlalchemy import func
        user = User.query.filter(func.lower(User.username) == username.lower()).first()

        if user is None:
            errors["username"] = t("errors.username_not_found")
        elif not check_password_hash(user.password, password):
            errors["password"] = t("errors.incorrect_password")
        else:
            from app.services.profile_security import start_session
            from app.services.preferences_service import START_PAGES, get_preferences
            session.clear()
            login_user(user)
            start_session(user)
            return redirect(url_for(START_PAGES[get_preferences(user)['start_page']]))

    return render_template('login.html', errors=errors, form_data=form_data)

@_auth.route('/logout', methods=['GET', 'POST'])
@login_required
def logout():
    """Обробляє маршрут `logout`."""
    if request.method == 'GET':
        return render_template('profile/logout.html')
    from datetime import datetime
    from app.models import db
    from app.services.profile_security import current_session
    row = current_session()
    if row:
        row.revoked_at = datetime.utcnow()
        db.session.commit()
    logout_user()
    session.clear()
    return redirect(url_for('auth.login'))

