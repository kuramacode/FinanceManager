import sqlite3
from contextlib import closing
import sys; import os

from app.utils.database import sqlite_db_path

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.config import Config  # Тепер це спрацює!

def _db_path() -> str: 
    """Повертає шлях до поточної SQLite-бази даних."""
    return sqlite_db_path()

def _period_clause(start=None, end=None) -> tuple[str, list]:
    clause = ""
    params = []
    if start is not None:
        clause += " AND date >= ?"
        params.append(start.strftime("%Y-%m-%d %H:%M:%S"))
    if end is not None:
        clause += " AND date < ?"
        params.append(end.strftime("%Y-%m-%d %H:%M:%S"))
    return clause, params


def _sum_transactions(user_id, kind, start=None, end=None, currency=None):
    from app.models import Transactions, User, db
    from app.services.financial_summary import converted_total
    from app.services.preferences_service import get_preferences
    target = currency or get_preferences(db.session.get(User, user_id))['primary_currency']
    query = Transactions.query.filter_by(user_id=user_id, type=kind)
    if start is not None:
        query = query.filter(Transactions.date >= start)
    if end is not None:
        query = query.filter(Transactions.date < end)
    return converted_total([(abs(row.amount), row.currency_code) for row in query], target)


def get_sum_income(userId, start=None, end=None, currency=None):
    return _sum_transactions(userId, 'income', start, end, currency)


def get_sum_expense(userId, start=None, end=None, currency=None):
    return _sum_transactions(userId, 'expense', start, end, currency)

def get_last_transactions(userId, start=None, end=None):
    """Повертає останні транзакції користувача."""
    with closing(sqlite3.connect(_db_path())) as database:
        database.row_factory = sqlite3.Row
        cur = database.cursor()
        period_clause, period_params = _period_clause(start, end)
        cur.execute(
            f'''SELECT * FROM transactions
               WHERE user_id = ?{period_clause}
               ORDER BY date DESC
               LIMIT 5''',
            (userId, *period_params),
        )
        return cur.fetchall()
    

