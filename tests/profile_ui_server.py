"""Run the browser fixture with a temporary synthetic database, never users.db."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_profile import ProfileTests
from app.models import db, Transactions
from app.services.preferences_service import local_now


def main():
    fixture = ProfileTests()
    fixture.setUp()
    try:
        fixture.app.jinja_env.auto_reload = True
        fixture.user.first_name = 'Alex'
        fixture.user.last_name = 'Morgan'
        fixture.user.bio = 'A little more clarity, every day.'
        fixture.user.preferences = {'language': 'en', 'primary_currency': 'USD'}
        fixture.account.balance = 3200
        for number in range(1, 10):
            db.session.add(Transactions(
                user_id=fixture.uid, account_id=fixture.account.id,
                category_id=fixture.category.id, type='expense',
                amount=number * 12, currency_code='USD', date=local_now(),
                description=f'Weekly purchase {number}',
            ))
        db.session.commit()
        fixture.app.run(host='127.0.0.1', port=5014, debug=False, use_reloader=False)
    finally:
        fixture.tearDown()


if __name__ == '__main__':
    main()
