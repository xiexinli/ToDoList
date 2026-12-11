from flight_host import ShortQueryService
from intent_host import Current, QueryOnceIntent
from ledger_host import Ledger, bootstrap_fixture
from budget_host import seed_budget_fixture
from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Thread, Event
import sqlite3, sys
I = ('op-1','account-A','sha256:fixture','backend-A:generation-1')
def event(n='A'): return QueryOnceIntent(*I,event_id=n,expected_version=1)
r = dict(http=200,identity=I,trusted=True,terminal=True,released=True)
class Stub:
 def __init__(self): self.entered, self.release = Event(), Event()
 def query(self, identity):
  self.entered.set()
  if not self.release.wait(2): raise TimeoutError('有界本地fixture超时')
  return r
with TemporaryDirectory() as d:
 p=Path(d)/'fixture.db';bootstrap_fixture(p);l=Ledger(p)
 assert l.reserve(I);seed_budget_fixture(l,I,2);l.close()
 q=Stub();s=ShortQueryService(p,Current(I,I),q,r);out=[]
 t=Thread(target=lambda:out.append(s.handle(event())),daemon=True);t.start()
 try:
  assert q.entered.wait(2)
  print('竞争点击:',s.handle(event('B')))
  print('在途撤权:',s.set_current(Current(I,('revoked',*I[1:]))))
 finally: q.release.set();t.join(3)
 assert not t.is_alive()
 print('迟到回写:',out[0]);print('本地flight:',s._flight)
 l=Ledger(p);print('账本:',l.c.execute('SELECT state,slot FROM ops').fetchone())
 print('剩余预算:',l.c.execute('SELECT remaining FROM query_budget').fetchone()[0]);l.close()
 print('环境: Python',sys.version.split()[0],'SQLite',sqlite3.sqlite_version)
 print('usage=NOT_EXECUTED（无模型调用；仅共享实例Host本地查询桩）')
