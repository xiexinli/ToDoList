"""12个测试方法；全部是单进程顺序或同步重入fixture，不是真实并发。"""
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from intent_host import QueryOnceIntent, Current, QueryService
from ledger_host import Ledger, bootstrap_fixture
from budget_host import seed_budget_fixture, PersistentBudget
from query_host import QueryStub
from ui_host import Snapshot, project

class IntentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.p = Path(self.tmp.name) / 'ops.db'; bootstrap_fixture(self.p)
        self.i = ('op-1', 'account-A', 'sha256:fixture', 'backend-A:generation-1')
        l = Ledger(self.p); self.assertTrue(l.reserve(self.i)); seed_budget_fixture(l, self.i, 2); l.close()
        self.current = Current(self.i, self.i)
        self.q = QueryStub([{'http':404}, {'http':404}])
        self.svc = QueryService(self.p, lambda:self.current, self.q)
        self.e = QueryOnceIntent(*self.i, event_id='e1', expected_version=1)
        self.panel = project(Snapshot(remaining=2, scope_approved=True))
        self.assertTrue(self.panel.query_enabled)

    def read(self, sql):
        l=Ledger(self.p)
        try: return l.c.execute(sql).fetchone()
        finally: l.close()

    def change(self, sql):
        l=Ledger(self.p)
        try: l.c.execute(sql)
        finally: l.close()

    def rejected(self, e=None):
        out=self.svc.handle(e or self.e)
        self.assertFalse(out.admitted); self.assertEqual(self.q.calls, [])
        return out

    def test_01_render_and_construct_never_query(self):
        self.assertEqual(self.q.calls, []); self.assertEqual(self.read('SELECT remaining FROM query_budget'), (2,))
        project(Snapshot(remaining=2, scope_approved=True))
        self.assertEqual(self.q.calls, [])

    def test_02_commit_visible_before_query(self):
        original=self.q.query
        def observe(i):
            self.assertEqual(self.read('SELECT remaining FROM query_budget'), (1,))
            return original(i)
        self.q.query=observe
        out=self.svc.handle(self.e); self.assertTrue(out.admitted)
        self.assertEqual(self.q.calls, [self.i]); self.assertIn('证据不充分', out.reason)
        self.assertEqual(self.read('SELECT state,slot FROM ops'), ('UNKNOWN',1))

    def test_03_storage_unavailable_or_missing(self):
        self.current=replace(self.current, store_ok=False); self.rejected()
        self.current=replace(self.current, store_ok=True)
        self.svc.path=Path(self.tmp.name)/'missing.db'; self.rejected(); self.assertFalse(self.svc.path.exists())
        self.svc.path=self.p; self.change('DROP TABLE query_budget'); self.rejected()
        self.svc.read_current=lambda: (_ for _ in ()).throw(OSError('fixture')); self.rejected()

    def test_04_full_identity_rechecked(self):
        for k in range(4):
            with self.subTest(field=k):
                wrong=list(self.i); wrong[k]='changed'
                self.current=replace(self.current, identity=tuple(wrong)); self.rejected()
        self.current=Current(self.i,self.i)
        self.change("UPDATE ops SET account='other'"); self.rejected()
        self.rejected(replace(self.e, digest=''))

    def test_05_scope_or_contract_revoked_after_render(self):
        self.current=replace(self.current, contract=False); self.rejected()
        self.current=replace(self.current, contract=True, scope=('other',*self.i[1:])); self.rejected()
        self.assertEqual(self.read('SELECT remaining FROM query_budget'), (2,))

    def test_06_current_budget_not_displayed_budget(self):
        self.change('UPDATE query_budget SET remaining=0'); self.rejected()
        self.assertTrue(self.panel.query_enabled)
        self.change('DELETE FROM query_budget'); self.rejected()

    def test_07_current_inflight_after_render(self):
        self.current=replace(self.current, inflight=True); self.rejected()
        self.assertTrue(self.panel.query_enabled)

    def test_08_version_optional_not_authorization(self):
        self.current=replace(self.current, version=2); self.rejected()
        self.current=replace(self.current, contract=False)
        self.rejected(replace(self.e,expected_version=None))
        self.current=replace(self.current,contract=True)
        self.assertTrue(self.svc.handle(replace(self.e,expected_version=None)).admitted)

    def test_09_event_replay_consumed_only_in_process(self):
        self.assertTrue(self.svc.handle(self.e).admitted)
        self.assertFalse(self.svc.handle(self.e).admitted); self.assertEqual(len(self.q.calls),1)
        # 服务重建去重丢失，但持久预算未补额；不声称跨进程exactly-once。
        restarted=QueryService(self.p,lambda:self.current,self.q)
        self.assertTrue(restarted.handle(self.e).admitted); self.assertEqual(len(self.q.calls),2)
        self.assertEqual(self.read('SELECT remaining FROM query_budget'), (0,))

    def test_10_double_click_synchronous_reentry(self):
        original=self.q.query; outcomes=[]
        def reenter(i):
            outcomes.append(self.svc.handle(replace(self.e,event_id='e2')))
            return original(i)
        self.q.query=reenter
        self.assertTrue(self.svc.handle(self.e).admitted)
        self.assertFalse(outcomes[0].admitted); self.assertIn('在途',outcomes[0].reason)
        self.assertEqual(len(self.q.calls),1); self.assertFalse(self.svc.busy)

    def test_11_failed_query_no_refund_failed_take_no_query(self):
        self.q.replies=[TimeoutError('fixture')]
        out=self.svc.handle(self.e); self.assertTrue(out.admitted); self.assertIn('查询或验证失败',out.reason)
        self.assertEqual(self.read('SELECT remaining FROM query_budget'),(1,))
        self.assertFalse(self.svc.busy)
        with patch.object(PersistentBudget,'take',return_value=False):
            out=self.svc.handle(replace(self.e,event_id='e2'))
            self.assertTrue(out.admitted); self.assertIn('预算不可用',out.reason)
        self.assertEqual(len(self.q.calls),1)
        self.assertEqual(self.read('SELECT state,slot FROM ops'),('UNKNOWN',1))

    def test_12_terminal_requires_old_verifier_and_finish(self):
        reply=dict(http=200,identity=self.i,trusted=True,terminal=True,released=True)
        self.q.replies=[reply,reply]; self.svc.receipt=None
        self.assertIn('证据不充分',self.svc.handle(self.e).reason)
        self.svc.receipt=reply
        self.assertIn('终结并释放',self.svc.handle(replace(self.e,event_id='e2')).reason)
        self.assertEqual(self.read('SELECT state,slot FROM ops'),('TERMINAL',None))
        self.assertFalse(self.svc.handle(replace(self.e,event_id='e3')).admitted)
        self.assertEqual(len(self.q.calls),2)

if __name__=='__main__': unittest.main(verbosity=2)
