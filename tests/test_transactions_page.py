from datetime import datetime
import io
import unittest

from werkzeug.security import generate_password_hash

from app import create_app
from app.models import Accounts, Categories, Transactions, User, db
from tests.test_support import make_test_db_uri


class TestTransactionsPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Готує спільне тестове оточення для всього класу тестів."""
        cls.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "SQLALCHEMY_DATABASE_URI": make_test_db_uri(),
            }
        )
        cls.ctx = cls.app.app_context()
        cls.ctx.push()

    @classmethod
    def tearDownClass(cls):
        """Очищає спільне тестове оточення після завершення класу тестів."""
        cls.ctx.pop()

    def setUp(self):
        """Готує тестове оточення перед виконанням кожного тесту."""
        db.session.remove()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

    def _create_user(self, username="alice", email="alice@example.com", password="secret123"):
        """Створює допоміжні тестові дані у функції `_create_user`."""
        user = User(
            username=username,
            email=email,
            password=generate_password_hash(password),
        )
        db.session.add(user)
        db.session.commit()
        return user

    def _create_category(self, user_id, name, type_):
        """Створює допоміжні тестові дані у функції `_create_category`."""
        category = Categories(
            name=name,
            user_id=user_id,
            emoji=name[:1].upper(),
            type=type_,
            built_in=False,
        )
        db.session.add(category)
        db.session.commit()
        return category

    def _create_account(self, user_id, name="Cash", currency_code="USD", status="active"):
        """Створює допоміжні тестові дані у функції `_create_account`."""
        account = Accounts(
            name=name,
            balance=0,
            status=status,
            currency_code=currency_code,
            emoji=name[:1].upper(),
            type="cash",
            user_id=user_id,
        )
        db.session.add(account)
        db.session.commit()
        return account

    def _login(self, username="alice", password="secret123"):
        """Виконує тестовий вхід користувача."""
        return self.client.post(
            "/login",
            data={"username": username, "password": password},
            follow_redirects=False,
        )

    def test_get_transactions_page_renders_embedded_transaction_data(self):
        """Перевіряє сценарій `get_transactions_page_renders_embedded_transaction_data`."""
        user = self._create_user()
        category = self._create_category(user.id, "Food", "expense")

        transaction = Transactions(
            amount=19.99,
            date=datetime(2026, 4, 17, 12, 30),
            description="Lunch",
            user_id=user.id,
            category_id=category.id,
            type="expense",
            currency_code="USD",
        )
        db.session.add(transaction)
        db.session.commit()

        self._login(user.username, "secret123")
        response = self.client.get("/transactions")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="transactions-data"', html)
        self.assertIn("Lunch", html)

    def test_post_create_transaction_persists_account_and_currency(self):
        """Перевіряє сценарій `post_create_transaction_persists_account_and_currency`."""
        user = self._create_user()
        category = self._create_category(user.id, "Food", "expense")
        account = self._create_account(user.id, name="Wallet", currency_code="EUR")

        self._login(user.username, "secret123")
        response = self.client.post(
            "/transactions",
            data={
                "action": "create",
                "description": "Lunch",
                "amount": "12.50",
                "currency_code": "EUR",
                "type": "expense",
                "category_id": str(category.id),
                "account_id": str(account.id),
                "date": "2026-04-17",
                "time": "13:45",
                "return_filter": "expense",
            },
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/transactions", response.headers["Location"])

        transaction = Transactions.query.filter_by(user_id=user.id, description="Lunch").first()
        self.assertIsNotNone(transaction)
        self.assertEqual(transaction.category_id, category.id)
        self.assertEqual(transaction.account_id, account.id)
        self.assertEqual(transaction.currency_code, "EUR")
        self.assertEqual(float(transaction.amount), 12.5)
        self.assertEqual(transaction.date, datetime(2026, 4, 17, 13, 45))

    def test_post_update_and_delete_transaction(self):
        """Перевіряє сценарій `post_update_and_delete_transaction`."""
        user = self._create_user()
        expense_category = self._create_category(user.id, "Bills", "expense")
        income_category = self._create_category(user.id, "Salary", "income")
        account = self._create_account(user.id, name="Checking", currency_code="USD")

        transaction = Transactions(
            amount=80,
            date=datetime(2026, 4, 10, 9, 15),
            description="Old entry",
            user_id=user.id,
            category_id=expense_category.id,
            type="expense",
            account_id=account.id,
            currency_code="USD",
        )
        db.session.add(transaction)
        db.session.commit()

        self._login(user.username, "secret123")

        update_response = self.client.post(
            "/transactions",
            data={
                "action": "update",
                "transaction_id": str(transaction.id),
                "description": "Salary payout",
                "amount": "1200",
                "currency_code": "USD",
                "type": "income",
                "category_id": str(income_category.id),
                "account_id": str(account.id),
                "date": "2026-04-11",
                "time": "08:00",
                "return_filter": "income",
            },
            follow_redirects=False,
        )

        self.assertEqual(update_response.status_code, 302)

        updated = db.session.get(Transactions, transaction.id)
        self.assertIsNotNone(updated)
        self.assertEqual(updated.description, "Salary payout")
        self.assertEqual(float(updated.amount), 1200.0)
        self.assertEqual(updated.type, "income")
        self.assertEqual(updated.category_id, income_category.id)
        self.assertEqual(updated.date, datetime(2026, 4, 11, 8, 0))

        delete_response = self.client.post(
            "/transactions",
            data={
                "action": "delete",
                "transaction_id": str(transaction.id),
                "return_filter": "all",
            },
            follow_redirects=False,
        )

        self.assertEqual(delete_response.status_code, 302)
        self.assertIsNone(db.session.get(Transactions, transaction.id))

    def test_post_import_csv_imports_valid_rows_and_reports_skips(self):
        """CSV import creates only valid transactions for the current user."""
        user = self._create_user()
        other_user = self._create_user(username="bob", email="bob@example.com")
        expense_category = self._create_category(user.id, "Food", "expense")
        income_category = self._create_category(user.id, "Salary", "income")
        self._create_category(other_user.id, "Private", "expense")
        self._create_account(user.id, name="Wallet", currency_code="EUR")
        self._create_account(other_user.id, name="Secret", currency_code="USD")

        csv_body = "\n".join(
            [
                "amount,date,time,type,category,account,currency,description",
                "12.50,2026-04-17,13:45,expense,Food,Wallet,EUR,Lunch",
                "1200,2026-04-18,,income,Salary,,USD,Paycheck",
                "9.99,2026-04-19,10:00,expense,Unknown,Wallet,EUR,Bad category",
                "15,2026-04-20,11:00,expense,Food,Secret,USD,Wrong account",
            ]
        )

        self._login(user.username, "secret123")
        response = self.client.post(
            "/transactions",
            data={
                "action": "import_csv",
                "csv_file": (io.BytesIO(csv_body.encode("utf-8")), "transactions.csv"),
                "return_filter": "all",
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn("status=warning", response.headers["Location"])

        user_transactions = Transactions.query.filter_by(user_id=user.id).order_by(Transactions.description.asc()).all()
        other_transactions = Transactions.query.filter_by(user_id=other_user.id).all()

        self.assertEqual(len(user_transactions), 2)
        self.assertEqual(len(other_transactions), 0)

        by_description = {transaction.description: transaction for transaction in user_transactions}
        self.assertEqual(by_description["Lunch"].category_id, expense_category.id)
        self.assertEqual(by_description["Lunch"].currency_code, "EUR")
        self.assertEqual(by_description["Lunch"].date, datetime(2026, 4, 17, 13, 45))
        self.assertEqual(by_description["Paycheck"].category_id, income_category.id)
        self.assertIsNone(by_description["Paycheck"].account_id)


if __name__ == "__main__":
    unittest.main()
