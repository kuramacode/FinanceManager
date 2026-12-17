from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

from .profile import SecurityEvent, UserSession
from .dashboard import DashboardLayout, DashboardPreferences

from .accounts import Accounts
from .budget_categories import BudgetCategory
from .budgets import Budget
from .categories import Categories
from .currencies import Currency
from .exchange_rates import ExchangeRate
from .planned_expenses import PlannedExpense
from .transactions import Transactions
from .user import User

__all__ = [
    "db",
    "DashboardLayout",
    "DashboardPreferences",
    "Accounts",
    "Budget",
    "BudgetCategory",
    "Categories",
    "Currency",
    "ExchangeRate",
    "PlannedExpense",
    "Transactions",
    "User",
]
