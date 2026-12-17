"""Deterministic synthetic browser fixture; never reads or edits users.db."""
import sys
from pathlib import Path
from datetime import timedelta
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_dashboard_workspace import WorkspaceTests
from app.models import db, Categories, Transactions, Accounts, Budget, BudgetCategory
from app.services.preferences_service import local_now


def main():
    fixture=WorkspaceTests();fixture.setUp()
    try:
        fixture.app.jinja_env.auto_reload=True
        fixture.user.preferences={'language':'en','primary_currency':'USD'}
        fixture.account.name='Everyday account';fixture.account.balance=9200
        savings=Accounts(user_id=fixture.uid,name='Savings account',balance=7000,currency_code='USD')
        salary=Categories(user_id=fixture.uid,name='Salary',type='income')
        travel=Categories(user_id=fixture.uid,name='Transport',type='expense')
        home=Categories(user_id=fixture.uid,name='Home & utilities',type='expense')
        db.session.add_all([savings,salary,travel,home]);db.session.flush()
        now=local_now()
        for i in range(100):
            when=now-timedelta(days=i)
            for cat,amount,name in [(fixture.category,12+i%7*3,'Groceries'),(travel,4+i%4,'Daily transport')]:
                db.session.add(Transactions(user_id=fixture.uid,account_id=fixture.account.id,category_id=cat.id,type='expense',amount=amount,currency_code='USD',date=when,description=name))
            if i%30==0:
                db.session.add(Transactions(user_id=fixture.uid,account_id=fixture.account.id,category_id=salary.id,type='income',amount=3200,currency_code='USD',date=when,description='Monthly salary'))
                db.session.add(Transactions(user_id=fixture.uid,account_id=fixture.account.id,category_id=home.id,type='expense',amount=900,currency_code='USD',date=when,description='Rent'))
        budget=Budget(user_id=fixture.uid,name='Food & groceries',amount_limit=700,currency_code='USD',period_type='monthly',start_date=now.date()-timedelta(days=100),end_date=now.date())
        db.session.add(budget);db.session.flush();db.session.add(BudgetCategory(budget_id=budget.id,category_id=fixture.category.id))
        db.session.execute(db.insert(Transactions), [dict(user_id=fixture.uid, account_id=fixture.account.id,
            category_id=fixture.category.id, type='expense', amount=0.10, currency_code='USD',
            date=now-timedelta(days=i%90, minutes=i%120), description='Daily micro purchase') for i in range(15000)])
        db.session.commit()
        fixture.app.run(host='127.0.0.1',port=5016,debug=False,use_reloader=False)
    finally:fixture.tearDown()


if __name__=='__main__':main()
