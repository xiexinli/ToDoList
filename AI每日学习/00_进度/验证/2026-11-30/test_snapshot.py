import unittest, sqlite3
from dataclasses import replace, FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest.mock import patch
from ledger_host import Ledger, bootstrap_fixture
from budget_host import seed_budget_fixture
from intent_host import Current, QueryOnceIntent
from flight_host import ShortQueryService
from query_host import QueryStub
from snapshot_host import read_frame, present
from ui_host import Phase
I = ('op-1','account-A','sha256:fixture','backend-A:generation-1')
def receipt(i=I): return dict(http=200,identity=i,trusted=True,terminal=True,released=True)
class Slow:
    def __init__(self,r): self.r=r;self.entered=Event();self.release=Event();self.calls=[]
    def query(self,i):
        self.calls.append(i);self.entered.set()
        if not self.release.wait(4): raise TimeoutError('有界Host等待')
        return self.r
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)/'fixture.db';bootstrap_fixture(self.p)
        l=Ledger(self.p);self.assertTrue(l.reserve(I));seed_budget_fixture(l,I,1);l.close()
        self.r=receipt();self.q=QueryStub([{'http':404}]);self.s=ShortQueryService(self.p,Current(I,I),self.q,self.r)
    def sql(self,query,args=()):
        c=sqlite3.connect(str(self.p));c.execute(query,args);c.commit();c.close()
    def start(self,r=None):
        q=Slow(r or {'http':404});s=ShortQueryService(self.p,Current(I,I),q,self.r);out=[]
        t=Thread(target=lambda:out.append(s.handle(QueryOnceIntent(*I,event_id='one',expected_version=1))),daemon=True)
        t.start();self.addCleanup(self.stop,q,t)
        self.assertTrue(q.entered.wait(2),'未进入查询桩')
        return s,q,t,out
    def stop(self,q,t): q.release.set();t.join(3);self.assertFalse(t.is_alive(),'线程未结束')
    def test_01_read_only_immutable_waiting(self):
        before=self.p.read_bytes();f=read_frame(self.s)
        self.assertEqual(f.snapshot.phase,Phase.WAITING);self.assertEqual(f.snapshot.remaining,1)
        self.assertTrue(present(f).query_enabled);self.assertEqual(self.p.read_bytes(),before);self.assertEqual(self.q.calls,[])
        with self.assertRaises(FrozenInstanceError): f.snapshot.remaining=0
        with self.assertRaises(FrozenInstanceError): f.version=0
    def test_02_real_thread_zero_budget_querying_then_unknown(self):
        s,q,t,out=self.start();f=read_frame(s)
        self.assertEqual(f.snapshot.phase,Phase.QUERYING);self.assertEqual(f.snapshot.remaining,0)
        self.assertEqual(present(f).title,'正在查询');self.assertFalse(present(f).query_enabled)
        self.stop(q,t);after=read_frame(s)
        self.assertEqual(after.snapshot.phase,Phase.WAITING);self.assertEqual(present(after).title,'查询次数已用完')
        self.assertFalse(after.snapshot.finish_committed);self.assertTrue(out[0].admitted);self.assertEqual(len(q.calls),1)
    def test_03_revoke_inflight_old_version_still_querying(self):
        s,q,t,out=self.start(self.r);self.assertTrue(s.set_current(Current(I,('revoked',*I[1:]))).admitted)
        f=read_frame(s);self.assertEqual((f.version,f.flight_version),(2,1))
        self.assertEqual(f.snapshot.phase,Phase.QUERYING);self.assertFalse(f.snapshot.scope_approved)
        self.assertEqual(present(f).title,'正在查询');self.assertIn('不等于远端取消',present(f).detail)
        self.stop(q,t);after=read_frame(s);self.assertEqual(after.snapshot.phase,Phase.WAITING)
        self.assertFalse(after.snapshot.finish_committed);self.assertEqual(present(after).title,'查询未获批准')
    def test_04_confirm_requires_terminal_commit_and_same_proof(self):
        self.s.query=QueryStub([self.r]);self.assertTrue(self.s.handle(QueryOnceIntent(*I,event_id='one')).admitted)
        f=read_frame(self.s);self.assertEqual(f.snapshot.phase,Phase.CONFIRMED)
        self.assertTrue(f.snapshot.finish_committed);self.assertEqual(present(f).title,'已确认结束')
        self.s.receipt=None;self.assertEqual(read_frame(self.s).snapshot.phase,Phase.WAITING)
    def test_05_unknown_with_plausible_receipt_never_confirmed(self):
        f=read_frame(self.s);self.assertEqual(f.snapshot.phase,Phase.WAITING);self.assertFalse(f.snapshot.finish_committed)
    def test_06_finish_commit_failure_keeps_unknown(self):
        real=Ledger.finish
        def deny(l,*a,**k):
            l.c.set_authorizer(lambda action,a,c,d,e: sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_TRANSACTION and a=='COMMIT' else sqlite3.SQLITE_OK)
            return real(l,*a,**k)
        self.s.query=QueryStub([self.r])
        with patch.object(Ledger,'finish',deny): self.s.handle(QueryOnceIntent(*I,event_id='one'))
        f=read_frame(self.s);self.assertEqual(f.snapshot.phase,Phase.WAITING);self.assertEqual(f.snapshot.remaining,0)
        self.assertFalse(f.snapshot.finish_committed)
    def test_07_missing_db_and_busy_read_not_no_pending(self):
        missing=ShortQueryService(self.p.parent/'missing.db',Current(I,I),self.q)
        self.assertFalse(read_frame(missing).snapshot.store_ok);self.assertFalse(Path(missing.path).exists())
        c=sqlite3.connect(str(self.p));c.execute('BEGIN EXCLUSIVE')
        try:
            f=read_frame(self.s);self.assertFalse(f.snapshot.store_ok);self.assertNotEqual(f.snapshot.phase,Phase.NO_PENDING)
            self.assertEqual(present(f).title,'存储不可用')
        finally:c.rollback();c.close()
    def test_08_missing_budget_not_zero_or_enabled(self):
        self.sql('DELETE FROM query_budget');f=read_frame(self.s)
        self.assertIsNone(f.snapshot.remaining);self.assertEqual(present(f).title,'预算不可读');self.assertFalse(present(f).query_enabled)
    def test_09_identity_mismatch_and_bad_terminal_proof(self):
        self.s.set_current(Current(('op-1','other',*I[2:]),I));f=read_frame(self.s)
        self.assertFalse(f.snapshot.identity_matches);self.assertFalse(present(f).query_enabled)
        self.s.set_current(Current(I,I));l=Ledger(self.p);self.assertTrue(l.finish(I,trusted=True,terminal=True,released=True));l.close()
        for bad in [receipt(('op-1','other',*I[2:])),dict(self.r,terminal=False),dict(self.r,released=False),dict(self.r,http=404)]:
            self.s.receipt=bad;self.assertFalse(read_frame(self.s).snapshot.finish_committed)
    def test_10_return_lock_timeout_keeps_flight(self):
        s,q,t,out=self.start(self.r);self.assertTrue(s._lock.acquire(timeout=1))
        try:
            q.release.set();t.join(2);self.assertFalse(t.is_alive());self.assertEqual(len(out),1)
            f=read_frame(s);self.assertEqual(f.snapshot.phase,Phase.RESTORING)
        finally:s._lock.release()
        f=read_frame(s);self.assertEqual(f.snapshot.phase,Phase.QUERYING);self.assertIsNotNone(s._flight)
        self.assertEqual(f.snapshot.remaining,0);self.assertFalse(f.snapshot.finish_committed)
    def test_11_current_thread_connection_and_detached_frame(self):
        frames=[];errors=[]
        def worker():
            try:frames.append(read_frame(self.s))
            except Exception as e:errors.append(e)
        t=Thread(target=worker);t.start();t.join(3)
        self.assertFalse(t.is_alive());self.assertEqual(errors,[]);self.assertEqual(len(frames),1)
        self.s.set_current(Current(I,('revoked',*I[1:])))
        self.assertEqual(frames[0].version,1);self.assertTrue(frames[0].snapshot.scope_approved)
        self.assertEqual(read_frame(self.s).version,2)
    def test_12_reliable_empty_and_hidden_do_not_query(self):
        self.sql('DELETE FROM ops');f=read_frame(self.s,hidden=True)
        self.assertEqual(f.snapshot.phase,Phase.NO_PENDING);self.assertFalse(present(f).query_enabled)
        self.assertEqual(self.q.calls,[]);self.assertIn('不取消',present(f).dismiss_label)
if __name__=='__main__': unittest.main(verbosity=2)
