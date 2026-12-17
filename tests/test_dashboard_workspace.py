import copy
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from datetime import timedelta
from unittest.mock import patch
from app.models import db, Transactions, Categories, Accounts, DashboardLayout, DashboardPreferences, Budget, BudgetCategory
from app.dashboard.registry import PRESETS, preset_widgets
from app.dashboard.analytics import invalidate_cache
from app.services.preferences_service import local_now
from tests import test_profile as profile_helpers


class WorkspaceTests(unittest.TestCase):
    setUp = profile_helpers.ProfileTests.setUp
    tearDown = profile_helpers.ProfileTests.tearDown
    token = profile_helpers.ProfileTests.token
    login = profile_helpers.ProfileTests.login
    call = profile_helpers.ProfileTests.call

    def bootstrap(self):
        response = self.client.get('/api/dashboard/workspaces')
        self.assertEqual(response.status_code, 200)
        return response.json

    def dataset(self, **filters):
        response = self.call('POST', '/api/dashboard/analytics', {'queries': [{'key': 'test', 'filters': {'period':'30d', 'currency':'USD', **filters}}]})
        self.assertEqual(response.status_code, 200)
        result = response.json['results']['test']
        self.assertNotIn('error', result)
        return result['data']

    def test_workspace_save_reload_relogin_and_default(self):
        initial = self.bootstrap()
        row = initial['layouts'][0]
        self.assertEqual(len(initial['registry']), 24)
        document = {k:v for k,v in row.items() if k != 'id'}
        document['name'] = 'Personal'
        document['widgets'][0]['title'] = 'My totals'
        document['widgets'][1]['hidden'] = True
        result = self.call('PUT', f'/api/dashboard/workspaces/{row["id"]}', document)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json['revision'], row['revision']+1)
        self.assertEqual(self.bootstrap()['layouts'][0]['widgets'][0]['title'], 'My totals')
        other = self.call('POST', '/api/dashboard/workspaces', {'name':'Income work', 'preset':'income'}).json
        self.call('PATCH', '/api/dashboard/preferences', {'default_layout_id':row['id'], 'active_layout_id':other['id']})
        self.call('POST', '/logout', {})
        self.login(self.client)
        final = self.bootstrap()
        self.assertEqual(final['preferences']['active_layout_id'], row['id'])
        self.assertEqual(final['layouts'][0]['name'], 'Personal')

    def test_all_presets_roundtrip_and_independent_widgets(self):
        for key in PRESETS:
            response = self.call('POST','/api/dashboard/workspaces',{'name':key,'preset':key})
            self.assertEqual(response.status_code,201,response.text)
            row=response.json
            document={k:v for k,v in row.items() if k!='id'}
            if document['widgets']:
                document['widgets'][0]['config']['global_filters']=False
                document['widgets'][0]['config']['filters']={'currency':'USD','accounts':[self.account.id]}
            response=self.call('PUT',f'/api/dashboard/workspaces/{row["id"]}',document)
            self.assertEqual(response.status_code,200,response.text)

    def test_ownership_read_write_delete_and_filter_isolation(self):
        initial=self.bootstrap()
        bob=self.app.test_client();self.login(bob,'bob')
        private=bob.get('/api/dashboard/workspaces').json['layouts'][0]
        path=f'/api/dashboard/workspaces/{private["id"]}'
        self.assertEqual(self.call('PUT',path,{}).status_code,404)
        self.assertEqual(self.call('DELETE',path).status_code,404)
        self.assertEqual(self.call('POST','/api/dashboard/workspaces',{'name':'Steal','duplicate_id':private['id']}).status_code,404)
        self.assertEqual(self.call('PATCH','/api/dashboard/preferences',{'active_layout_id':private['id']}).status_code,404)
        bad=self.call('POST','/api/dashboard/analytics',{'queries':[{'key':'x','filters':{'accounts':[self.other_account.id]}}]}).json
        self.assertIn('error',bad['results']['x'])
        data=self.dataset()
        self.assertEqual(data['summary']['expense'],10)
        self.assertNotIn('Private',str(data))
        self.assertNotIn('Private',str(initial))

    def test_schema_validation_overlap_and_stale_writes(self):
        row=self.bootstrap()['layouts'][0]
        doc={k:v for k,v in row.items() if k!='id'}
        for modify in (lambda d:d.update(schema_version=99),lambda d:d['widgets'][0].update(w=13),
                       lambda d:d['widgets'][1].update(id=d['widgets'][0]['id']),
                       lambda d:d['widgets'][1].update(x=0,y=0),
                       lambda d:d['widgets'][0]['config'].update(animation='yes'),
                       lambda d:d['widgets'][0]['config'].update(chart='sankey'),
                       lambda d:d.update(filters={'period':'custom','start':'2026-11-30','end':'2026-11-01'})):
            bad=copy.deepcopy(doc);modify(bad)
            self.assertIn(self.call('PUT',f'/api/dashboard/workspaces/{row["id"]}',bad).status_code,(400,409))
        self.assertEqual(self.call('PUT',f'/api/dashboard/workspaces/{row["id"]}',doc).status_code,200)
        self.assertEqual(self.call('PUT',f'/api/dashboard/workspaces/{row["id"]}',doc).status_code,409)

    def test_csrf_auth_and_malformed_batches(self):
        self.assertEqual(self.app.test_client().get('/api/dashboard/workspaces').status_code,401)
        self.assertEqual(self.client.post('/api/dashboard/workspaces',json={'name':'No token'}).status_code,400)
        for data in ({'queries':[]},{'queries':[{}]*25},{'queries':[{'key':'x','filters':{}},{'key':'x','filters':{}}]}):
            self.assertEqual(self.call('POST','/api/dashboard/analytics',data).status_code,400)

    def test_concurrent_first_load_shares_one_workspace(self):
        clients=[self.app.test_client() for _ in range(4)]
        for client in clients:
            self.login(client)
        barrier=Barrier(len(clients))
        def fetch(client):
            barrier.wait(timeout=5)
            response=client.get('/api/dashboard/workspaces')
            return response.status_code,response.json
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(fetch,clients))
        self.assertEqual([status for status,_ in results],[200]*4)
        self.assertEqual(len({data['layouts'][0]['id'] for _,data in results}),1)
        self.assertEqual(DashboardLayout.query.filter_by(user_id=self.uid).count(),1)

    def test_currency_transfer_opening_and_legacy_negative_semantics(self):
        now=local_now()
        for kind,amount,currency,days in [('income',100,'USD',1),('expense',80,'UAH',1),('transfer',20,'USD',1),('expense',-5,'USD',1),('income',50,'USD',40)]:
            db.session.add(Transactions(user_id=self.uid,account_id=self.account.id,category_id=self.category.id,type=kind,amount=amount,currency_code=currency,date=now-timedelta(days=days)))
        db.session.commit()
        data=self.dataset()
        self.assertEqual(data['summary']['income'],100)
        self.assertEqual(data['summary']['expense'],17)  # 10 + 80/40 + abs(-5)
        self.assertEqual(data['summary']['transfers'],20)
        self.assertEqual(data['summary']['opening'],150)
        self.assertEqual(data['summary']['closing'],213)
        self.assertEqual(data['daily'][-1]['balance'],213)
        self.assertEqual(data['summary']['net'],83)
        self.assertTrue(data['warnings']['negative_legacy'])
        self.assertEqual(sum(x['count'] for x in data['histogram']),5)
        income_only=self.dataset(types=['income'])
        self.assertEqual(income_only['summary']['expense'],0)
        self.assertEqual(income_only['summary']['closing'],213)

    def test_missing_rates_are_errors_not_zero_and_other_batch_survives(self):
        db.session.add(Transactions(user_id=self.uid,account_id=None,category_id=self.category.id,type='expense',amount=20,currency_code='JPY',date=local_now()))
        db.session.commit()
        result=self.call('POST','/api/dashboard/analytics',{'queries':[{'key':'bad','filters':{'currency':'USD'}},
            {'key':'good','filters':{'currency':'USD','accounts':[self.account.id]}}]}).json['results']
        self.assertIn('Exchange rate unavailable',result['bad']['error'])
        self.assertEqual(result['good']['data']['summary']['expense'],10)

    def test_empty_negative_balance_and_zero_income(self):
        Transactions.query.filter_by(user_id=self.uid).delete();self.account.balance=-30;db.session.commit()
        data=self.dataset()
        self.assertEqual(data['summary']['count'],0)
        self.assertEqual(data['summary']['closing'],-30)
        self.assertIsNone(data['summary']['savings_rate'])
        self.assertEqual(data['forecast'],[])
        Accounts.query.filter_by(user_id=self.uid).delete();db.session.commit();invalidate_cache()
        self.assertEqual(self.dataset()['accounts'],[])

    def test_compare_custom_period_and_drilldown_csv(self):
        now=local_now().date().isoformat()
        data=self.dataset(period='custom',start=now,end=now,comparison='custom',compare_start=now,compare_end=now)
        self.assertEqual(data['summary']['previous']['expense'],10)
        payload={'filters':{'period':'custom','start':now,'end':now,'categories':[self.category.id]},'page':1}
        result=self.call('POST','/api/dashboard/transactions',payload).json
        self.assertEqual(result['total'],1)
        payload.pop('page');payload['export']='csv'
        response=self.call('POST','/api/dashboard/transactions',payload)
        self.assertIn("'=SUM",response.text)
        self.assertNotIn('Private',response.text)

    def test_budget_signed_expenses_and_projection(self):
        today=local_now().date()
        budget=Budget(user_id=self.uid,name='Food plan',amount_limit=100,currency_code='USD',period_type='monthly',start_date=today.replace(day=1),end_date=today)
        db.session.add(budget);db.session.flush();db.session.add(BudgetCategory(budget_id=budget.id,category_id=self.category.id))
        db.session.add(Transactions(user_id=self.uid,account_id=self.account.id,category_id=self.category.id,type='expense',amount=-3,currency_code='USD',date=local_now()))
        db.session.commit()
        data=self.dataset()
        self.assertEqual(data['budgets'][0]['spent'],7)
        self.assertGreaterEqual(data['budgets'][0]['projected'],7)

    def test_cache_reuse_and_write_invalidation(self):
        with patch('app.dashboard.analytics.build_dataset',wraps=__import__('app.dashboard.analytics',fromlist=['build_dataset']).build_dataset) as build:
            self.dataset();self.dataset();self.assertEqual(build.call_count,1)
            self.call('PATCH','/api/profile/preferences',{'primary_currency':'USD'})
            self.dataset();self.assertEqual(build.call_count,2)

    def test_budget_conversion_failure_is_isolated_from_activity(self):
        today=local_now().date()
        budget=Budget(user_id=self.uid,name='JPY plan',amount_limit=10000,currency_code='JPY',period_type='monthly',start_date=today.replace(day=1),end_date=today)
        db.session.add(budget);db.session.flush();db.session.add(BudgetCategory(budget_id=budget.id,category_id=self.category.id));db.session.commit()
        data=self.dataset()
        self.assertEqual(data['summary']['expense'],10)
        self.assertIn('Exchange rate unavailable',data['budgets'][0]['error'])

    def test_history_timezone_comparison_and_widget_limits(self):
        from app.dashboard.configuration import date_ranges
        with self.app.test_request_context():
            result=date_ranges({'period':'custom','start':'2024-02-29','end':'2024-02-29','comparison':'year'})
            self.assertEqual(result[2].isoformat(),'2023-02-28')
        row=self.bootstrap()['layouts'][0];doc={k:v for k,v in row.items() if k!='id'}
        doc['schema_version']=True
        self.assertEqual(self.call('PUT',f'/api/dashboard/workspaces/{row["id"]}',doc).status_code,409)
        doc['schema_version']=1;doc['widgets']=[{}]*49
        self.assertEqual(self.call('PUT',f'/api/dashboard/workspaces/{row["id"]}',doc).status_code,400)

    def test_large_dataset_aggregates_full_counts_and_bounds_payload(self):
        now=local_now()
        db.session.execute(db.insert(Transactions),[dict(user_id=self.uid,account_id=self.account.id,category_id=self.category.id,type='expense',amount=1,currency_code='USD',date=now-timedelta(days=i%25),description='Repeated purchase') for i in range(15000)])
        db.session.commit()
        data=self.dataset()
        self.assertEqual(data['summary']['count'],15001)
        self.assertEqual(data['summary']['expense'],15010)
        self.assertEqual(len(data['points']),1200)
        self.assertEqual(len(data['daily']),30)
        self.assertEqual(sum(v['count'] for v in data['histogram']),15001)
        self.assertTrue(data['sampled'])
        self.assertEqual(len(data['forecast']),31)

    def test_account_export_and_deletion_include_layouts(self):
        self.bootstrap()
        from app.services.profile_service import export_account,delete_account
        self.assertEqual(len(export_account(self.user)['dashboard_layouts']),1)
        delete_account(self.user);db.session.commit()
        self.assertEqual(DashboardLayout.query.filter_by(user_id=self.uid).count(),0)
        self.assertIsNone(db.session.get(DashboardPreferences,self.uid))


if __name__=='__main__':
    unittest.main()
