from datetime import date, datetime
import unittest

from werkzeug.security import generate_password_hash

from app import create_app
from app.models import Accounts, Budget, BudgetCategory, Categories, PlannedExpense, Transactions, User, db
from app.services.month_state_service import MonthStateService
from tests.test_support import make_test_db_uri


class TestMonthStatePanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Configures the shared app for month state tests."""
        cls.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "month-state-secret",
                "SQLALCHEMY_DATABASE_URI": make_test_db_uri(),
            }
        )
        cls.ctx = cls.app.app_context()
        cls.ctx.push()

    @classmethod
    def tearDownClass(cls):
        """Releases the shared app context."""
        cls.ctx.pop()

    def setUp(self):
        """Resets database state before each test."""
        db.session.remove()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()
        self.service = MonthStateService()

    def _create_user(self, username="alice", email="alice@example.com", password="secret123"):
        user = User(
            username=username,
            email=email,
            password=generate_password_hash(password),
        )
        db.session.add(user)
        db.session.commit()
        return user

    def _create_category(self, user_id, name, type_="expense"):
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

    def _login(self, username="alice", password="secret123"):
        return self.client.post(
            "/login",
            data={"username": username, "password": password},
            follow_redirects=False,
        )

    def _seed_month_state_fixture(self):
        user = self._create_user()
        food = self._create_category(user.id, "Food")
        transport = self._create_category(user.id, "Transport")
        subscriptions = self._create_category(user.id, "Subscriptions")

        account = Accounts(
            name="Main wallet",
            balance=1000,
            status="active",
            currency_code="UAH",
            emoji="W",
            type="cash",
            subtitle="",
            note="",
            user_id=user.id,
        )
        db.session.add(account)
        db.session.commit()

        budget = Budget(
            user_id=user.id,
            name="Food budget",
            desc="Monthly food limit",
            amount_limit=200,
            currency_code="UAH",
            period_type="custom",
            start_date=date(2030, 7, 1),
            end_date=date(2030, 7, 31),
        )
        db.session.add(budget)
        db.session.commit()
        db.session.add(BudgetCategory(budget_id=budget.id, category_id=food.id))

        db.session.add(
            Transactions(
                amount=260,
                date=datetime(2030, 7, 10, 9, 0),
                description="Groceries",
                user_id=user.id,
                category_id=food.id,
                type="expense",
                account_id=account.id,
                currency_code="UAH",
            )
        )

        db.session.add_all(
            [
                PlannedExpense(
                    title="Netflix",
                    amount=100,
                    due_date=date(2030, 7, 16),
                    category_id=subscriptions.id,
                    is_required=True,
                    status="planned",
                    currency_code="UAH",
                    user_id=user.id,
                ),
                PlannedExpense(
                    title="Internet",
                    amount=80,
                    due_date=date(2030, 7, 20),
                    category_id=transport.id,
                    is_required=True,
                    status="planned",
                    currency_code="UAH",
                    user_id=user.id,
                ),
                PlannedExpense(
                    title="Mobile",
                    amount=60,
                    due_date=date(2030, 7, 26),
                    category_id=transport.id,
                    is_required=True,
                    status="planned",
                    currency_code="UAH",
                    user_id=user.id,
                ),
                PlannedExpense(
                    title="Cinema",
                    amount=45,
                    due_date=date(2030, 7, 18),
                    category_id=transport.id,
                    is_required=False,
                    status="planned",
                    currency_code="UAH",
                    user_id=user.id,
                ),
                PlannedExpense(
                    title="Already paid",
                    amount=55,
                    due_date=date(2030, 7, 21),
                    category_id=transport.id,
                    is_required=True,
                    status="paid",
                    currency_code="UAH",
                    user_id=user.id,
                ),
            ]
        )
        db.session.commit()
        return user

    def test_month_state_service_calculates_safe_limit_and_risks(self):
        user = self._seed_month_state_fixture()

        state = self.service.get_month_financial_state(
            user.id,
            target_month=date(2030, 7, 1),
            today=date(2030, 7, 14),
        )

        self.assertTrue(state["has_data"])
        self.assertEqual(state["days_left"], 18)
        self.assertEqual(state["target_currency"], "UAH")
        self.assertEqual(state["current_balance"], 740.0)
        self.assertEqual(state["planned_required_expenses"], 240.0)
        self.assertEqual(state["current_run_rate"], 41)
        self.assertEqual(state["daily_safe_limit"], 28)
        self.assertEqual(state["safe_limit_after_upcoming_payments"], 31)
        self.assertEqual(state["state"], "warning")

        self.assertEqual(len(state["overspent_categories"]), 1)
        self.assertEqual(state["overspent_categories"][0]["label"], "Food")
        self.assertEqual(state["overspent_categories"][0]["overspent_amount"], 60.0)

        upcoming_titles = [item["title"] for item in state["upcoming_expenses"]]
        self.assertEqual(upcoming_titles, ["Netflix", "Cinema", "Internet", "Mobile"])
        self.assertEqual(state["upcoming_expenses"][0]["days_left"], 2)
        self.assertTrue(state["upcoming_expenses"][0]["is_required"])

    def test_dashboard_month_state_api_and_page_render(self):
        user = self._seed_month_state_fixture()
        self._login(user.username, "secret123")

        api_response = self.client.get("/api/dashboard/month-state?month=2030-07")
        self.assertEqual(api_response.status_code, 200)
        payload = api_response.get_json()
        self.assertIn("daily_safe_limit", payload)
        self.assertIn("upcoming_expenses", payload)
        self.assertEqual(payload["target_currency"], "UAH")
        self.assertEqual(payload["upcoming_expenses"][0]["title"], "Netflix")

        page_response = self.client.get("/dashboard")
        self.assertEqual(page_response.status_code, 200)
        html = page_response.get_data(as_text=True)
        self.assertIn('id="monthStatePanel"', html)
        self.assertIn("/api/dashboard/month-state", html)
        self.assertIn("Month State", html)


if __name__ == "__main__":
    unittest.main()
