import unittest

from werkzeug.security import generate_password_hash

from app import create_app
from app.content.lead.expense_calendar_service import build_expense_calendar_view
from app.models import User, db
from tests.test_support import make_test_db_uri


class TestExpenseCalendarPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Configures the shared app for expense calendar tests."""
        cls.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "expense-calendar-test-secret",
                "SQLALCHEMY_DATABASE_URI": make_test_db_uri(),
            }
        )
        cls.ctx = cls.app.app_context()
        cls.ctx.push()

    @classmethod
    def tearDownClass(cls):
        """Releases the shared expense calendar app context."""
        cls.ctx.pop()

    def setUp(self):
        """Resets the database before each expense calendar test."""
        db.session.remove()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

    def _create_user(self, username="alice", email="alice@example.com", password="secret123"):
        """Creates a test user."""
        user = User(
            username=username,
            email=email,
            password=generate_password_hash(password),
        )
        db.session.add(user)
        db.session.commit()
        return user

    def _login(self, username="alice", password="secret123"):
        """Signs in the test user."""
        return self.client.post(
            "/login",
            data={"username": username, "password": password},
            follow_redirects=False,
        )

    def test_mockup_route_renders_default_classic_layout(self):
        """Ensures the mockup route renders the default classic calendar layout."""
        user = self._create_user()
        self._login(user.username, "secret123")

        response = self.client.get("/calendar/mockup")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Expense Calendar - Ledger", html)
        self.assertIn('data-layout="classic"', html)
        self.assertIn("Daily ledger", html)
        self.assertIn("Silpo", html)
        self.assertIn('data-calendar-day-trigger="', html)
        self.assertIn("expense-calendar-day-data", html)
        self.assertEqual(html.count('id="expenseCalendarDayModal"'), 1)
        self.assertIn('class="modal-overlay expense-day-modal-overlay"', html)
        self.assertIn("/calendar/mockup?layout=analytics", html)
        self.assertIn("/calendar/mockup?layout=minimal", html)

    def test_mockup_route_switches_between_layouts(self):
        """Ensures the mockup route can switch between analytics and minimal layouts."""
        user = self._create_user()
        self._login(user.username, "secret123")

        analytics_response = self.client.get("/calendar/mockup?layout=analytics")
        minimal_response = self.client.get("/calendar/mockup?layout=minimal")

        self.assertEqual(analytics_response.status_code, 200)
        self.assertEqual(minimal_response.status_code, 200)

        analytics_html = analytics_response.get_data(as_text=True)
        minimal_html = minimal_response.get_data(as_text=True)

        self.assertIn('data-layout="analytics"', analytics_html)
        self.assertIn("Spend heatmap", analytics_html)
        self.assertIn('data-layout="minimal"', minimal_html)
        self.assertIn("Focus days", minimal_html)

    def test_service_keeps_actual_and_planned_day_totals_separate(self):
        """Ensures day cells expose separate actual and planned totals."""
        page = build_expense_calendar_view(layout="classic")
        day_19 = None
        day_24 = None

        for week in page["calendar"]["weeks"]:
            for cell in week["cells"]:
                if cell["is_current_month"] and cell["day"] == 19:
                    day_19 = cell
                if cell["is_current_month"] and cell["day"] == 24:
                    day_24 = cell

        self.assertIsNotNone(day_19)
        self.assertIsNotNone(day_24)
        self.assertTrue(day_19["has_actual"])
        self.assertTrue(day_19["has_planned"])
        self.assertTrue(day_19["total_text"])
        self.assertTrue(day_19["planned_total_text"])
        self.assertFalse(day_19["preview_is_planned"])
        self.assertTrue(day_19["compact_total_text"])
        self.assertEqual(day_19["primary_category"], "Utilities")
        self.assertIn("planned", [flag["tone"] for flag in day_19["status_flags"]])
        self.assertIn("recurring", [flag["tone"] for flag in day_19["status_flags"]])
        self.assertEqual(day_19["detail"]["actual_items"][0]["title"], "Kyiv Energy")
        self.assertEqual(day_19["detail"]["planned_items"][0]["title"], "Internet provider renewal")

        self.assertFalse(day_24["has_actual"])
        self.assertTrue(day_24["has_planned"])
        self.assertFalse(day_24["total_text"])
        self.assertTrue(day_24["planned_total_text"])
        self.assertTrue(day_24["preview_is_planned"])
        self.assertIn("planned", [flag["tone"] for flag in day_24["status_flags"]])
        self.assertEqual(day_24["detail"]["planned_items"][0]["title"], "Gym renewal")
        self.assertIn(day_19["iso"], page["calendar"]["day_details"])


if __name__ == "__main__":
    unittest.main()
