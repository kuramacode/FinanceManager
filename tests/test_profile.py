import csv
import gc
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config as AlembicConfig
from PIL import Image
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import generate_password_hash, check_password_hash

from app import create_app
from app.models import (db, User, Accounts, Categories, Transactions, Budget, BudgetCategory,
                        Currency, ExchangeRate, PlannedExpense, UserSession, SecurityEvent)
from app.services.preferences_service import local_now


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({'TESTING': True, 'SECRET_KEY': 'profile-test-secret', 'CSRF_ENABLED': True,
                               'SQLALCHEMY_DATABASE_URI': 'sqlite:///' + str(Path(self.temp.name) / 'profile.db')})
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.session.execute(text('PRAGMA foreign_keys=ON'))
        self.user = User(username='alice', email='alice@example.test', password=generate_password_hash('original-pass-123'))
        self.other = User(username='bob', email='bob@example.test', password=generate_password_hash('original-pass-123'))
        db.session.add_all([self.user, self.other])
        db.session.flush()
        self.account = Accounts(user_id=self.user.id, name='My account', balance=100, currency_code='USD')
        self.other_account = Accounts(user_id=self.other.id, name='Private account', balance=999, currency_code='USD')
        self.category = Categories(user_id=self.user.id, name='Food', type='expense')
        self.other_category = Categories(user_id=self.other.id, name='Private food', type='expense')
        db.session.add_all([self.account, self.other_account, self.category, self.other_category])
        db.session.flush()
        self.tx = Transactions(user_id=self.user.id, account_id=self.account.id, category_id=self.category.id,
                               type='expense', amount=10, currency_code='USD', date=local_now(), description='=SUM(1,2)')
        db.session.add_all([self.tx, Transactions(user_id=self.other.id, account_id=self.other_account.id,
                           category_id=self.other_category.id, type='expense', amount=500, currency_code='USD',
                           date=local_now(), description='Private transaction'),
                           Currency(code='UAH', name='Hryvnia', flag='UA'), Currency(code='USD', name='Dollar', flag='US'),
                           Currency(code='JPY', name='Yen', flag='JP'),
                           ExchangeRate(base_code='UAH', target_code='USD', rate=40, date=datetime(2026,11,15).date(), source='nbu')])
        db.session.commit()
        self.uid = self.user.id
        self.other_id = self.other.id
        self.client = self.app.test_client()
        self.login(self.client)

    def tearDown(self):
        db.session.remove()
        db.engine.dispose()
        self.ctx.pop()
        gc.collect()
        self.temp.cleanup()

    def token(self, client=None):
        with (client or self.client).session_transaction() as state:
            return state.get('_csrf_token', '')

    def login(self, client, username='alice', password='original-pass-123'):
        client.get('/login')
        return client.post('/login', data={'username': username, 'password': password, 'csrf_token': self.token(client)})

    def call(self, method, path, data=None, client=None):
        client = client or self.client
        return client.open(path, method=method, json=data, headers={'X-CSRF-Token': self.token(client)})

    def test_profile_page_and_all_direct_sections(self):
        for section in ('overview', 'personal', 'financial', 'appearance', 'security', 'notifications', 'privacy'):
            response = self.client.get('/profile?section=' + section)
            self.assertEqual(response.status_code, 200)
            self.assertIn(f'data-section="{section}"', response.text)
            self.assertNotIn('Private account', response.text)

    def test_anonymous_page_redirect_and_api_unauthorized(self):
        anonymous = self.app.test_client()
        self.assertEqual(anonymous.get('/profile').status_code, 302)
        self.assertEqual(anonymous.get('/api/profile').status_code, 401)

    def test_identity_normalization_and_escape(self):
        response = self.call('PATCH', '/api/profile', {'first_name': '<script>x</script>', 'email': ' NEW@Example.test ', 'username': 'alice.new'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['profile']['email'], 'new@example.test')
        self.assertIn('&lt;script&gt;', self.client.get('/profile').text)
        self.assertEqual(SecurityEvent.query.filter_by(user_id=self.uid, kind='email_changed').count(), 1)

    def test_identity_uniqueness_case_insensitive(self):
        for data in ({'username': 'BOB'}, {'email': 'BOB@EXAMPLE.TEST'}):
            self.assertEqual(self.call('PATCH', '/api/profile', data).status_code, 409)

    def test_identity_validation_and_no_user_id_override(self):
        for data in ({'username':'../../bad'}, {'email':'bad@'}, {'bio':'a'*301}, {'user_id':self.other_id}, {'username':None}):
            self.assertEqual(self.call('PATCH', '/api/profile', data).status_code, 400)
        self.assertEqual(db.session.get(User, self.other_id).username, 'bob')

    def test_csrf_required_on_all_mutations(self):
        for method, path in [('PATCH','/api/profile'), ('PATCH','/api/profile/preferences'), ('POST','/api/profile/avatar'),
                             ('DELETE','/api/profile/avatar'), ('POST','/api/profile/change-password'),
                             ('DELETE','/api/profile/account'), ('POST','/api/profile/sessions/revoke-others')]:
            response = self.client.open(path, method=method, json={})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json['code'], 'csrf')

    def test_preferences_survive_logout_and_login(self):
        data = {'theme':'dark', 'language':'uk', 'primary_currency':'USD', 'timezone':'Europe/Kyiv',
                'start_page':'profile', 'hide_amounts':True, 'default_account_id':self.account.id}
        self.assertEqual(self.call('PATCH','/api/profile/preferences',data).status_code, 200)
        self.call('POST','/logout')
        response = self.login(self.client)
        self.assertTrue(response.location.endswith('/profile'))
        prefs = self.client.get('/api/profile').json['profile']['preferences']
        for key,value in data.items(): self.assertEqual(prefs[key],value)
        self.assertIn('Ваш обліковий запис', self.client.get('/profile').text)

    def test_preferences_validation_and_account_ownership(self):
        for data in ({'theme':'bad'}, {'language':'ru'}, {'timezone':'Mars'}, {'first_day_of_week':True},
                     {'hide_amounts':'false'}, {'financial_month_start':29}, {'primary_currency':'BAD'},
                     {'large_transaction_threshold':float('inf')}, {'default_account_id':self.other_account.id}):
            self.assertEqual(self.call('PATCH','/api/profile/preferences',data).status_code,400)

    def test_language_switch_persists_to_profile(self):
        response = self.client.post('/language/uk', data={'csrf_token':self.token(),'next':'/profile'})
        self.assertEqual(response.status_code,302)
        self.assertEqual(db.session.get(User,self.uid).preferences['language'],'uk')

    def test_currency_conversion_does_not_change_history_or_balances(self):
        self.call('PATCH','/api/profile/preferences',{'primary_currency':'UAH'})
        summary = self.client.get('/api/profile/overview').json['summary']
        self.assertEqual(summary['balance'],3600)
        self.assertEqual(summary['expenses'],400)
        self.assertEqual(summary['transactions'],1)
        self.call('PATCH','/api/profile/preferences',{'primary_currency':'USD'})
        summary = self.client.get('/api/profile/overview').json['summary']
        self.assertEqual(summary['balance'],90)
        self.assertEqual(float(db.session.get(Accounts,self.account.id).balance),100)
        self.assertEqual(float(db.session.get(Transactions,self.tx.id).amount),10)
        self.assertEqual(db.session.get(Transactions,self.tx.id).currency_code,'USD')
        self.assertIn('data-primary-currency="USD"',self.client.get('/analytics').text)

    def test_missing_exchange_rate_is_not_a_zero_total(self):
        ExchangeRate.query.delete(); db.session.commit()
        summary = self.client.get('/api/profile/overview').json['summary']
        self.assertIsNone(summary['balance']); self.assertIsNone(summary['expenses'])
        self.assertIn('one or more exchange rates are missing',self.client.get('/dashboard').text)

    def test_avatar_is_decoded_and_reencoded_with_safe_identifier(self):
        raw=io.BytesIO(); Image.new('RGB',(20,20),'red').save(raw,'PNG'); raw.seek(0)
        response=self.client.post('/api/profile/avatar',data={'avatar':(raw,'../../danger.png')},headers={'X-CSRF-Token':self.token()})
        self.assertEqual(response.status_code,200)
        avatar=self.client.get('/api/profile/avatar')
        self.assertEqual(avatar.mimetype,'image/webp')
        with Image.open(io.BytesIO(avatar.data)) as image:
            self.assertEqual(image.size,(256,256));self.assertEqual(image.format,'WEBP')
        self.assertNotIn('danger',response.text)
        self.assertEqual(self.call('DELETE','/api/profile/avatar').status_code,200)
        self.assertEqual(self.client.get('/api/profile/avatar').status_code,404)

    def test_avatar_rejects_fake_image_and_oversized_data(self):
        for raw,expected in [(b'<svg onload="bad()"/>',400),(b'x'*(5*1024*1024+1),413)]:
            response=self.client.post('/api/profile/avatar',data={'avatar':(io.BytesIO(raw),'photo.png')},headers={'X-CSRF-Token':self.token()})
            self.assertEqual(response.status_code,expected)
        self.assertIsNone(db.session.get(User,self.uid).avatar)

    def test_password_requires_old_password_and_quality(self):
        for data in [{'current_password':'wrong','new_password':'new-unique-password','confirm_password':'new-unique-password'},
                     {'current_password':'original-pass-123','new_password':'short','confirm_password':'short'},
                     {'current_password':'original-pass-123','new_password':'new-unique-password','confirm_password':'mismatch'}]:
            self.assertEqual(self.call('POST','/api/profile/change-password',data).status_code,400)
        self.assertTrue(check_password_hash(db.session.get(User,self.uid).password,'original-pass-123'))

    def test_password_change_revokes_other_session(self):
        other=self.app.test_client();self.login(other)
        response=self.call('POST','/api/profile/change-password',{'current_password':'original-pass-123','new_password':'new-unique-password','confirm_password':'new-unique-password'})
        self.assertEqual(response.status_code,200)
        self.assertTrue(check_password_hash(db.session.get(User,self.uid).password,'new-unique-password'))
        self.assertEqual(other.get('/api/profile').status_code,401)
        self.assertEqual(self.client.get('/api/profile').status_code,200)

    def test_password_attempt_throttle_persists_across_sessions(self):
        for _ in range(5): self.call('POST','/api/profile/change-password',{'current_password':'wrong'})
        other=self.app.test_client();self.login(other)
        response=self.call('DELETE','/api/profile/account',{'current_password':'original-pass-123','confirmation':'DELETE'},other)
        self.assertEqual(response.status_code,429)

    def test_session_revocation_and_ownership(self):
        other=self.app.test_client();self.login(other)
        bob=self.app.test_client();self.login(bob,'bob')
        sessions=self.client.get('/api/profile/sessions').json['sessions']
        self.assertEqual(len(sessions),2)
        self.assertEqual(sum(item['current'] for item in sessions),1)
        bob_id=bob.get('/api/profile/sessions').json['sessions'][0]['id']
        self.assertEqual(self.call('DELETE','/api/profile/sessions/'+bob_id).status_code,404)
        own_other=next(item['id'] for item in sessions if not item['current'])
        self.assertEqual(self.call('DELETE','/api/profile/sessions/'+own_other).status_code,200)
        self.assertEqual(other.get('/api/profile').status_code,401)
        self.assertEqual(bob.get('/api/profile').status_code,200)

    def test_revoke_all_other_sessions(self):
        other=self.app.test_client();self.login(other)
        self.assertEqual(self.call('POST','/api/profile/sessions/revoke-others').status_code,200)
        self.assertEqual(other.get('/api/profile').status_code,401)
        self.assertEqual(self.client.get('/api/profile').status_code,200)

    def test_json_export_contains_only_own_records_without_secrets(self):
        response=self.client.get('/api/profile/export?format=json')
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.json['accounts']),1)
        self.assertEqual(len(response.json['transactions']),1)
        for forbidden in ('Private account','Private transaction','token_hash','password','security_failures','_ledger_session'):
            self.assertNotIn(forbidden,response.text)
        self.assertIn('attachment',response.headers['Content-Disposition'])
        self.assertEqual(response.headers['Cache-Control'],'no-store')

    def test_csv_escapes_formula_and_quotes(self):
        response=self.client.get('/api/profile/export?format=csv')
        rows=list(csv.reader(io.StringIO(response.data.decode('utf-8-sig'))))
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[1][5],"'=SUM(1,2)")

    def test_delete_requires_confirmation_and_password(self):
        for data in ({'confirmation':'DELETE','current_password':'wrong'},{'current_password':'original-pass-123','confirmation':'no'}):
            self.assertEqual(self.call('DELETE','/api/profile/account',data).status_code,400)
        self.assertIsNotNone(db.session.get(User,self.uid))

    def test_delete_is_atomic_and_retains_other_user_and_dictionary(self):
        budget=Budget(user_id=self.uid,name='My budget',amount_limit=100,currency_code='USD',start_date=local_now().date(),end_date=local_now().date())
        db.session.add(budget);db.session.flush()
        db.session.add(BudgetCategory(budget_id=budget.id,category_id=self.category.id))
        db.session.add(PlannedExpense(user_id=self.uid,title='Plan',amount=50,due_date=local_now().date(),category_id=self.category.id))
        db.session.commit()
        response=self.call('DELETE','/api/profile/account',{'current_password':'original-pass-123','confirmation':'DELETE'})
        self.assertEqual(response.status_code,200)
        db.session.expire_all()
        self.assertEqual(User.query.filter_by(id=self.uid).count(),0)
        for model in (Transactions,Accounts,Categories,Budget,PlannedExpense,UserSession,SecurityEvent):
            self.assertEqual(model.query.filter_by(user_id=self.uid).count(),0)
        self.assertEqual(BudgetCategory.query.count(),0)
        self.assertIsNotNone(db.session.get(User,self.other_id))
        self.assertEqual(Transactions.query.filter_by(user_id=self.other_id).count(),1)
        self.assertEqual(Currency.query.count(),3)
        self.assertEqual(self.client.get('/api/profile').status_code,401)

    def test_database_failure_rolls_back_changes(self):
        with patch('app.profile.routes.commit',side_effect=SQLAlchemyError('internal details')):
            response=self.call('PATCH','/api/profile',{'first_name':'not saved'})
        self.assertEqual(response.status_code,500)
        self.assertNotIn('internal details',response.text)
        self.assertEqual(db.session.get(User,self.uid).first_name,'')

    def test_delete_failure_rolls_back_all_records_and_keeps_session(self):
        with patch('app.profile.routes.commit',side_effect=SQLAlchemyError('commit failed')):
            response=self.call('DELETE','/api/profile/account',{'current_password':'original-pass-123','confirmation':'DELETE'})
        self.assertEqual(response.status_code,500)
        self.assertEqual(User.query.filter_by(id=self.uid).count(),1)
        self.assertEqual(Transactions.query.filter_by(user_id=self.uid).count(),1)
        self.assertEqual(Accounts.query.filter_by(user_id=self.uid).count(),1)
        self.assertEqual(self.client.get('/api/profile').status_code,200)

    def test_notification_preferences_control_real_in_app_updates(self):
        self.call('PATCH','/api/profile/preferences',{'large_transactions':True,'large_transaction_threshold':100,'security_notifications':False})
        notices=self.client.get('/api/profile/notifications').json['notifications']
        self.assertEqual(len(notices),1)
        self.assertIn('SUM',notices[0]);self.assertNotIn('Private',''.join(notices))
        self.call('PATCH','/api/profile/preferences',{'large_transactions':False})
        self.assertEqual(self.client.get('/api/profile/notifications').json['notifications'],[])

    def test_calendar_week_start_and_financial_period(self):
        self.call('PATCH','/api/profile/preferences',{'first_day_of_week':6,'financial_month_start':15})
        with self.app.test_request_context():
            from app.content.lead.expense_calendar_service import _weekday_labels
            from app.utils.periods import resolve_period
            with patch('app.services.preferences_service.current_user',self.user):
                self.assertEqual(_weekday_labels()[0],'Sun')
                period=resolve_period('financial_month')
                self.assertEqual(period.start.day,15);self.assertEqual(period.end.day,15)


class ProfileMigrationTests(unittest.TestCase):
    def test_migration_command_backs_up_unversioned_legacy_database(self):
        from app.utils.migrate import migrate_database
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'legacy.db';uri='sqlite:///'+str(path)
            config=AlembicConfig(str(Path(__file__).resolve().parents[1]/'alembic.ini'));config.attributes['database_uri']=uri
            command.upgrade(config,'0001_legacy')
            engine=create_engine(uri)
            with engine.begin() as connection:
                connection.execute(text('DROP TABLE alembic_version'))
                connection.execute(text("INSERT INTO users(username,email,password,role,type) VALUES ('legacy','legacy@example.test','hash','user','personal')"))
            engine.dispose()
            backup=migrate_database(uri)
            self.assertTrue(backup.exists())
            previous=create_engine('sqlite:///'+str(backup))
            with previous.connect() as connection:
                self.assertEqual(connection.execute(text('SELECT username FROM users')).scalar(),'legacy')
                self.assertNotIn('preferences',[row[1] for row in connection.execute(text('PRAGMA table_info(users)'))])
            previous.dispose()

    def test_legacy_upgrade_preserves_rows_and_unknown_registration_date(self):
        with tempfile.TemporaryDirectory() as directory:
            uri='sqlite:///'+str(Path(directory)/'legacy.db')
            config=AlembicConfig(str(Path(__file__).resolve().parents[1]/'alembic.ini'))
            config.attributes['database_uri']=uri
            command.upgrade(config,'0001_legacy')
            engine=create_engine(uri)
            with engine.begin() as connection:
                connection.execute(text("INSERT INTO users(id, username,email,password,role,type) VALUES (1,'legacy','legacy@example.test','hash','user','personal')"))
            command.upgrade(config,'head')
            command.upgrade(config,'head')
            with engine.connect() as connection:
                user=connection.execute(text('SELECT username,password,created_at,preferences FROM users')).one()
                self.assertEqual(user[0],'legacy');self.assertEqual(user[1],'hash');self.assertIsNone(user[2]);self.assertEqual(json.loads(user[3]),{})
                self.assertEqual(connection.execute(text('SELECT COUNT(*) FROM currencies')).scalar(),6)
            engine.dispose()

    def test_new_database_upgrade(self):
        with tempfile.TemporaryDirectory() as directory:
            uri='sqlite:///'+str(Path(directory)/'fresh.db')
            config=AlembicConfig(str(Path(__file__).resolve().parents[1]/'alembic.ini'));config.attributes['database_uri']=uri
            command.upgrade(config,'head')
            engine=create_engine(uri)
            with engine.connect() as connection:
                self.assertEqual(connection.execute(text('SELECT version_num FROM alembic_version')).scalar(),'0003_dashboard')
            engine.dispose()


if __name__ == '__main__': unittest.main()
