from flask import Blueprint, request, redirect, url_for, render_template
from werkzeug.security import generate_password_hash
from sqlalchemy.exc import IntegrityError
from app.models import db, User
from app.services.profile_service import validate_identity, ProfileError
from app.i18n import translate as t

_register = Blueprint('register', __name__)

@_register.route('/register', methods=['GET', 'POST'])
def register():
    error = None
    if request.method == 'POST':
        try:
            values = validate_identity({'username': request.form.get('username', ''), 'email': request.form.get('email', '')})
            password = request.form.get('password', '')
            if not 8 <= len(password) <= 128:
                raise ProfileError('password_quality')
            if password != request.form.get('password_repeat'):
                raise ProfileError('password_mismatch')
            user = User(**values, password=generate_password_hash(password))
            db.session.add(user)
            db.session.commit()
            return redirect(url_for('auth.login'))
        except (ProfileError, IntegrityError) as exc:
            db.session.rollback()
            error = str(exc) if isinstance(exc, ProfileError) else t('profile.conflict')
    return render_template('register.html', error=error)
