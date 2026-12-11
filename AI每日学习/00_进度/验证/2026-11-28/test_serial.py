import sqlite3, sys, unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread, Event, Barrier
from serial_host import SerialQueryService
from intent_host import Current, QueryOnceIntent
from ledger_host import Ledger, bootstrap_fixture
from budget_host import seed_budget_fixture, PersistentBudget
I=('op-1','account-A','sha256:fixture','backend-A:generation-1')

def intent(n):return QueryOnceIntent(*I,event_id=n)
class Stub:
    def __init__(self, fn=None):self.calls=[];self.fn=fn
    def query(self,i):
        self.calls.append(i)
        return self.fn(i) if self.fn else {'http':404}
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)/'fixture.db';bootstrap_fixture(self.p)
        l=Ledger(self.p);self.assertTrue(l.reserve(I));seed_budget_fixture(l,I,2);l.close()
        self.q=Stub();self.s=SerialQueryService(self.p,Current(I,I),self.q)
    def state(self):
        l=Ledger(self.p)
        try:return l.c.execute('SELECT state,slot FROM ops').fetchone(),l.c.execute('SELECT remaining FROM query_budget').fetchone()[0]
        finally:l.close()
    def worker(self,fn):
        out=[]
        def run():
            try:out.append(fn())
            except BaseException as e:out.append(e)
        t=Thread(target=run,daemon=True);t.start();return t,out
    def join(self,t,out):
        t.join(3);self.assertFalse(t.is_alive(),'线程未在有界时间内退出')
        self.assertEqual(len(out),1)
        if isinstance(out[0],BaseException):raise out[0]
        return out[0]
    def while_query(self,action):
        entered,release=Event(),Event()
        def slow(i):
            entered.set()
            if not release.wait(2):raise TimeoutError('fixture wait timeout')
            return {'http':404}
        self.q.fn=slow;t,out=self.worker(lambda:self.s.handle(intent('owner')))
        try:
            self.assertTrue(entered.wait(2));action()
        finally:
            release.set();owner=self.join(t,out)
        self.assertTrue(owner.admitted);self.assertEqual(self.state(),(('UNKNOWN',1),1))
    def test_01_construct_and_snapshot_never_query(self):
        self.assertEqual(self.s.snapshot(),Current(I,I));self.assertEqual(self.q.calls,[])
        self.assertEqual(self.state(),(('UNKNOWN',1),2))
    def test_02_real_threads_race_one_admission(self):
        start,loser=Barrier(2,timeout=2),Event();timeout_errors=[]
        def slow(i):
            if not loser.wait(2):
                timeout_errors.append('竞争者等待超时');raise TimeoutError('fixture timeout')
            return {'http':404}
        self.q.fn=slow
        def run(n):
            start.wait();out=self.s.handle(intent(n))
            if not out.admitted:loser.set()
            return out
        a,oa=self.worker(lambda:run('A'));b,ob=self.worker(lambda:run('B'))
        try:ra=self.join(a,oa);rb=self.join(b,ob)
        finally:loser.set();a.join(3);b.join(3)
        self.assertEqual(sum(x.admitted for x in (ra,rb)),1)
        self.assertEqual(timeout_errors,[]);self.assertEqual(len(self.q.calls),1)
        self.assertEqual(self.state(),(('UNKNOWN',1),1))
    def test_03_other_thread_rejected_while_inflight(self):
        def action():
            t,out=self.worker(lambda:self.s.handle(intent('B')))
            self.assertFalse(self.join(t,out).admitted);self.assertIsNone(self.s.snapshot())
        self.while_query(action)
    def test_04_concurrent_same_event_and_later_replay(self):
        def action():
            t,out=self.worker(lambda:self.s.handle(intent('owner')))
            self.assertFalse(self.join(t,out).admitted)
        self.while_query(action);self.assertFalse(self.s.handle(intent('owner')).admitted)
    def test_05_revoke_during_query_not_applied_then_applied(self):
        revoked=Current(I,('revoked',*I[1:]))
        def action():
            t,out=self.worker(lambda:self.s.set_current(revoked))
            x=self.join(t,out);self.assertFalse(x.admitted);self.assertIn('未应用',x.reason)
        self.while_query(action)
        self.assertEqual(self.s.snapshot(),Current(I,I))
        self.assertTrue(self.s.set_current(revoked).admitted)
        self.assertFalse(self.s.handle(intent('after')).admitted);self.assertEqual(len(self.q.calls),1)
    def test_06_revocation_wins_before_thread_admission(self):
        self.assertTrue(self.s.set_current(Current(I,('revoked',*I[1:]))).admitted)
        t,out=self.worker(lambda:self.s.handle(intent('A')))
        self.assertFalse(self.join(t,out).admitted);self.assertEqual(self.q.calls,[])
        self.assertEqual(self.state(),(('UNKNOWN',1),2))
    def test_07_synchronous_reentry_no_deadlock(self):
        observed=[]
        def callback(i):
            observed.append(self.s.handle(intent('inner')))
            observed.append(self.s.set_current(Current(I,I,version=2)))
            return {'http':404}
        self.q.fn=callback;t,out=self.worker(lambda:self.s.handle(intent('A')))
        self.assertTrue(self.join(t,out).admitted);self.assertEqual(len(self.q.calls),1)
        self.assertEqual(len(observed),2);self.assertTrue(all(not x.admitted for x in observed))
    def test_08_query_exception_releases_lock_without_refund(self):
        def fail(i):raise TimeoutError('fixture')
        self.q.fn=fail;t,out=self.worker(lambda:self.s.handle(intent('A')))
        self.assertTrue(self.join(t,out).admitted);self.assertEqual(self.state(),(('UNKNOWN',1),1))
        self.q.fn=None;self.assertTrue(self.s.handle(intent('B')).admitted)
        self.assertEqual(self.state(),(('UNKNOWN',1),0))
    def test_09_exhaustion_even_service_recreated(self):
        for n in ('A','B'):self.assertTrue(self.s.handle(intent(n)).admitted)
        s=SerialQueryService(self.p,Current(I,I),self.q)
        self.assertFalse(s.handle(intent('C')).admitted);self.assertEqual(len(self.q.calls),2)
    def test_10_missing_store_identity_scope_and_type_fail_closed(self):
        for state in (Current(('different',*I[1:]),I),replace(Current(I,I),contract=False),replace(Current(I,I),store_ok=False)):
            self.assertTrue(self.s.set_current(state).admitted)
            self.assertFalse(self.s.handle(intent('A')).admitted)
        self.assertFalse(self.s.set_current({'scope':True}).admitted)
        missing=SerialQueryService(self.p.parent/'missing.db',Current(I,I),self.q)
        self.assertFalse(missing.handle(intent('A')).admitted)
        self.assertFalse((self.p.parent/'missing.db').exists());self.assertEqual(self.q.calls,[])
    def test_11_injected_take_false_does_not_query_or_strand_gate(self):
        from unittest.mock import patch
        with patch.object(PersistentBudget,'take',return_value=False):
            self.s.handle(intent('failed'))
        self.assertEqual(self.q.calls,[]);self.assertEqual(self.state(),(('UNKNOWN',1),2))
        self.assertTrue(self.s.set_current(Current(I,I,version=2)).admitted)
        self.assertTrue(self.s.handle(intent('next')).admitted)
    def test_12_only_verified_receipt_finishes_old_operation(self):
        good=dict(http=200,identity=I,trusted=True,terminal=True,released=True)
        q=Stub(lambda i:good);s=SerialQueryService(self.p,Current(I,I),q,receipt=good)
        self.assertTrue(s.handle(intent('A')).admitted)
        self.assertEqual(self.state(),(('TERMINAL',None),1))
        self.assertFalse(s.handle(intent('B')).admitted);self.assertEqual(len(q.calls),1)
if __name__=='__main__':
    print('EXECUTED_HOST Python='+sys.version.split()[0]+' SQLite='+sqlite3.sqlite_version,flush=True)
    unittest.main(verbosity=2)
