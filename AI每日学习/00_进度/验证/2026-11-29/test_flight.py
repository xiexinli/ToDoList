import unittest, sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread, Event, Barrier
from dataclasses import replace
from unittest.mock import patch
from ledger_host import Ledger, bootstrap_fixture
from budget_host import PersistentBudget, seed_budget_fixture
from intent_host import Current, QueryOnceIntent
from flight_host import ShortQueryService

I = ('op-1','account-A','sha256:fixture','backend-A:generation-1')
def event(n='click-1', identity=I, version=1):
    return QueryOnceIntent(*identity, event_id=n, expected_version=version)
def receipt(identity=I):
    return dict(http=200,identity=identity,trusted=True,terminal=True,released=True)

class Stub:
    def __init__(self, reply=None, slow=False):
        self.reply, self.slow = reply, slow
        self.entered, self.release, self.calls = Event(), Event(), []
    def query(self, identity):
        self.calls.append(identity); self.entered.set()
        if self.slow and not self.release.wait(2): raise TimeoutError('有界夹具超时')
        if isinstance(self.reply, Exception): raise self.reply
        return self.reply

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)/'ops.db'; bootstrap_fixture(self.p)
        l=Ledger(self.p); self.assertTrue(l.reserve(I)); seed_budget_fixture(l,I,3); l.close()
    def state(self):
        l=Ledger(self.p)
        try: return (l.c.execute('SELECT state,slot FROM ops WHERE op_id=?',(I[0],)).fetchone(),l.c.execute('SELECT remaining FROM query_budget').fetchone()[0])
        finally:l.close()
    def svc(self,q,r=None): return ShortQueryService(self.p,Current(I,I),q,r)
    def start(self,s):
        results=[]; t=Thread(target=lambda:results.append(s.handle(event())),daemon=True);t.start()
        self.assertTrue(s.query.entered.wait(2),'未进入query')
        self.addCleanup(self.stop,s.query,t);return t,results
    def stop(self,q,t):
        q.release.set();t.join(3);self.assertFalse(t.is_alive(),'线程未有界退出')
    def test_01_revoke_during_query_applies_and_blocks_late_receipt(self):
        r=receipt();q=Stub(r,True);s=self.svc(q,r);t,out=self.start(s)
        self.assertTrue(s.set_current(Current(I,('revoked',*I[1:]))).admitted)
        self.assertEqual(s._current.version,2);self.stop(q,t)
        self.assertIn('已变化',out[0].reason);self.assertEqual(self.state(),(('UNKNOWN',1),2));self.assertIsNone(s._flight)
    def test_02_barrier_same_instance_one_admitted(self):
        q=Stub({'http':404},True);s=self.svc(q);barrier=Barrier(3,timeout=2);out=[];denied=Event()
        def run(n):
            barrier.wait();result=s.handle(event(n));out.append(result)
            if not result.admitted:denied.set()
        ts=[Thread(target=run,args=(str(n),),daemon=True) for n in range(2)]
        for t in ts:t.start()
        try:
            barrier.wait();self.assertTrue(q.entered.wait(2));self.assertTrue(denied.wait(2),'竞争意图未结束')
        finally:
            q.release.set()
            for t in ts:t.join(3)
        self.assertTrue(all(not t.is_alive() for t in ts));self.assertEqual(sum(x.admitted for x in out),1)
        self.assertEqual(len(q.calls),1);self.assertEqual(self.state()[1],2)
    def test_03_sync_reentry_and_event_replay_no_second_query(self):
        q=Stub({'http':404});s=self.svc(q);original=q.query;inner=[]
        def reentry(i):inner.append(s.handle(event('reenter')));return original(i)
        q.query=reentry;self.assertTrue(s.handle(event()).admitted)
        self.assertFalse(inner[0].admitted);self.assertFalse(s.handle(event()).admitted);self.assertEqual(len(q.calls),1)
    def test_04_query_failure_no_refund_unknown_preserved(self):
        q=Stub(TimeoutError('fixture'));s=self.svc(q)
        self.assertTrue(s.handle(event()).admitted);self.assertEqual(self.state(),(('UNKNOWN',1),2));self.assertIsNone(s._flight)
    def test_05_bad_receipt_whitelist_and_full_identity(self):
        for bad in [dict(receipt()),receipt(('op-1','account-A','sha256:fixture','backend-A:generation-2')),
                    dict(receipt(),terminal=False),dict(receipt(),released=False)]:
            good=receipt();q=Stub(bad);s=self.svc(q,good if bad==good else bad)
            self.assertIn('不充分',s.handle(event()).reason)
            l=Ledger(self.p);self.assertEqual(l.c.execute('SELECT state,slot FROM ops').fetchone(),('UNKNOWN',1));l.close()
            # 每轮只为独立fixture重建；不是业务退款/补额。
            self.tmp.cleanup();self.setUp()
    def test_06_restore_same_identity_cannot_revive_old_version(self):
        r=receipt();q=Stub(r,True);s=self.svc(q,r);t,out=self.start(s)
        s.set_current(Current(I,('revoked',*I[1:])));s.set_current(Current(I,I))
        self.stop(q,t);self.assertEqual(s._current.version,3);self.assertIn('已变化',out[0].reason)
        self.assertFalse(s.handle(event('old',version=1)).admitted)
    def test_07_budget_commit_denied_no_query(self):
        real=PersistentBudget.take
        def reject(b):
            b.c.set_authorizer(lambda action,a,c,d,e: sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_TRANSACTION and a=='COMMIT' else sqlite3.SQLITE_OK)
            return real(b)
        q=Stub({'http':404});s=self.svc(q)
        with patch.object(PersistentBudget,'take',reject):self.assertFalse(s.handle(event()).admitted)
        self.assertEqual(q.calls,[]);self.assertEqual(self.state(),(('UNKNOWN',1),3));self.assertIsNone(s._flight)
    def test_08_finish_commit_denied_no_refund_no_release(self):
        real=Ledger.finish
        def reject(l,*a,**k):
            l.c.set_authorizer(lambda action,a,c,d,e: sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_TRANSACTION and a=='COMMIT' else sqlite3.SQLITE_OK)
            return real(l,*a,**k)
        r=receipt();s=self.svc(Stub(r),r)
        with patch.object(Ledger,'finish',reject):self.assertIn('未成功',s.handle(event()).reason)
        self.assertEqual(self.state(),(('UNKNOWN',1),2));self.assertIsNone(s._flight)
    def test_09_verified_terminal_only_unlocks_no_generation(self):
        r=receipt();q=Stub(r);s=self.svc(q,r)
        self.assertEqual(s.handle(event()).reason,'已对账：终结并释放')
        self.assertEqual(self.state(),(('TERMINAL',None),2));self.assertFalse(s.handle(event('after')).admitted);self.assertEqual(len(q.calls),1)
    def test_10_old_ticket_must_not_clear_successor_fault_injection(self):
        r=receipt();q=Stub(r,True);s=self.svc(q,r);t,out=self.start(s)
        new=('op-2',*I[1:])
        with s._lock:
            successor=replace(s._flight,token=99,identity=new,version=2);s._flight=successor
            l=Ledger(self.p);self.assertTrue(l.finish(I,trusted=True,terminal=True,released=True));self.assertTrue(l.reserve(new));l.close()
        self.stop(q,t);self.assertIs(s._flight,successor);self.assertIn('旧flight',out[0].reason)
        l=Ledger(self.p);self.assertEqual(l.c.execute('SELECT op_id,state,slot FROM ops WHERE slot=1').fetchone(),('op-2','UNKNOWN',1));l.close()
    def test_11_budget_exhaustion_and_missing_db_fail_closed(self):
        q=Stub({'http':404});s=self.svc(q)
        for n in range(3):self.assertTrue(s.handle(event(str(n))).admitted)
        self.assertFalse(s.handle(event('empty')).admitted);self.assertEqual(self.state(),(('UNKNOWN',1),0));self.assertEqual(len(q.calls),3)
        missing=ShortQueryService(self.p.parent/'missing.db',Current(I,I),q)
        self.assertFalse(missing.handle(event()).admitted);self.assertFalse((self.p.parent/'missing.db').exists())
    def test_12_thread_owned_connections_and_committed_budget_before_query(self):
        q=Stub({'http':404},True);s=self.svc(q);t,out=self.start(s)
        # 主线程另开连接；worker在锁外query期间预算已持久可见。
        self.assertEqual(self.state(),(('UNKNOWN',1),2))
        self.assertFalse(s.handle(event('competing')).admitted);self.stop(q,t)
        self.assertTrue(out[0].admitted);self.assertEqual(len(q.calls),1)

if __name__=='__main__':unittest.main(verbosity=2)
