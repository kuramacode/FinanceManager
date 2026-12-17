from flask import Flask, jsonify, request
from flask_login import LoginManager
from app.config import Config
from app.i18n import register_i18n
from app.utils.app_shell import get_app_shell_context
from app.utils.jinja_filters import color_change, format_date_for_website,category_name, category_emoji, currency_flag, get_difference_percentage, get_difference
from app.utils.database import (
    default_sqlite_path,
    ensure_sqlite_directory,
    make_test_database_uri,
    sqlite_path_from_uri,
)
from app.utils.main_scripts import get_username
from app.models import db
from app.models.user import User
import os

login_manager = LoginManager()

def _configure_database_uri_for_testing(app: Flask) -> None:
    """Налаштовує тестовий URI бази даних для застосунку."""
    if not app.config.get("TESTING"):
        return

    database_uri = str(app.config.get("SQLALCHEMY_DATABASE_URI") or "").strip()
    try:
        configured_path = sqlite_path_from_uri(database_uri)
    except ValueError:
        return

    if configured_path == default_sqlite_path():
        app.config["SQLALCHEMY_DATABASE_URI"] = make_test_database_uri()


def create_app(config_overrides=None):
    """Створює та налаштовує Flask-застосунок."""
    app = Flask(__name__, instance_relative_config=True)
    
    app.config.from_object(Config)
    if config_overrides:
        app.config.update(config_overrides)

    _configure_database_uri_for_testing(app)
    register_i18n(app)

    app.jinja_env.filters['color'] = color_change
    app.jinja_env.filters['format_date'] = format_date_for_website
    app.jinja_env.filters['category_name'] = category_name
    app.jinja_env.filters['category_emoji'] = category_emoji
    app.jinja_env.filters['lenght'] = len
    app.jinja_env.filters['currency_flag'] = currency_flag
    app.jinja_env.filters['to_lower'] = str.lower 
    
    app.jinja_env.globals['rate_difference'] = get_difference_percentage
    app.jinja_env.globals['difference'] = get_difference
    app.jinja_env.globals['username'] = get_username
    
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'

    @app.context_processor
    def inject_app_shell():
        return get_app_shell_context()
    
    db.init_app(app)
    from app.services.profile_security import register_security
    from app.services.preferences_service import get_preferences, format_money, format_user_date
    register_security(app)
    app.jinja_env.filters['money'] = format_money
    app.jinja_env.filters['user_date'] = format_user_date

    @app.context_processor
    def inject_preferences():
        from flask_login import current_user
        from app.services.profile_service import serialize_user
        from app.services.exchange_rates import load_latest_rates_from_db
        rates, _ = load_latest_rates_from_db()
        return {'preferences': get_preferences(), 'display_rates': rates,
                'shell_profile': serialize_user(current_user) if current_user.is_authenticated else None}
    blueprints = []
    from app.main.routes import _main; blueprints.append(_main)
    from app.auth.routes import _auth; blueprints.append(_auth)
    from app.register.routes import _register; blueprints.append(_register)
    from app.content.lead.dashboard import _dashboard; blueprints.append(_dashboard)
    from app.content.lead.analytics import _analytics; blueprints.append(_analytics)
    from app.content.lead.expense_calendar import _expense_calendar; blueprints.append(_expense_calendar)
    from app.content.lead.transactions import _transactions; blueprints.append(_transactions)
    from app.content.lead.history import _history; blueprints.append(_history)
    from app.content.money.budgets import _budgets; blueprints.append(_budgets)
    from app.content.money.accounts import _accounts; blueprints.append(_accounts)
    from app.content.manage.currency import _currency; blueprints.append(_currency)
    from app.content.manage.category import _categories; blueprints.append(_categories)
    from app.api.routes import _api
    from app.api.ai.ai import _ai
    from app.profile.routes import profile
    app.register_blueprint(profile)
    from app.dashboard.routes import dashboard_api, register_dashboard_cache
    app.register_blueprint(dashboard_api)
    register_dashboard_cache(app)
    app.register_blueprint(_api, url_prefix="/api")
    app.register_blueprint(_ai)
    for br in blueprints:
        app.register_blueprint(br)
    
    with app.app_context():
        db_path = ensure_sqlite_directory(app.config['SQLALCHEMY_DATABASE_URI'])
        if db_path is not None:
            os.makedirs(os.path.dirname(db_path), exist_ok=True)
        if app.config.get('TESTING'):
            db.create_all()
        else:
            from app.utils.schema import require_current_schema
            try:
                require_current_schema(db.engine)
            except Exception:
                db.engine.dispose()
                raise

    
    return app

@login_manager.user_loader
def load_user(user_id):
    """Завантажує користувача з бази даних для Flask-Login."""
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


@login_manager.unauthorized_handler
def unauthorized():
    from flask import redirect, url_for
    from app.i18n import translate as t
    if request.path.startswith('/api/'):
        return jsonify(error=t('profile.session_expired'), code='unauthorized', errors={}), 401
    return redirect(url_for('auth.login', next=request.path))
