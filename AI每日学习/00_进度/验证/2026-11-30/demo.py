from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Thread, Event
import sys, sqlite3
from ledger_host import Ledger, bootstrap_fixture
from budget_host import seed_budget_fixture
from intent_host import Current, QueryOnceIntent
from flight_host import ShortQueryService
from snapshot_host import read_frame, present
I=('op-1','account-A','sha256:fixture','backend-A:generation-1')
r=dict(http=200,identity=I,trusted=True,terminal=True,released=True)
class Stub:
    def __init__(self):self.entered,self.release=Event(),Event()
    def query(self,i):
        self.entered.set()
        if not self.release.wait(4):raise TimeoutError('Host有界等待')
        return r
with TemporaryDirectory() as d:
    p=Path(d)/'fixture.db';bootstrap_fixture(p);l=Ledger(p)
    assert l.reserve(I);seed_budget_fixture(l,I,1);l.close()
    q=Stub();s=ShortQueryService(p,Current(I,I),q,r);out=[]
    def show(label):
        f=read_frame(s);panel=present(f)
        print(label+': '+f.snapshot.phase.name+' | '+panel.title+' | remaining='+str(f.snapshot.remaining)+
              ' | version='+str(f.version)+' | flight_version='+str(f.flight_version)+' | enabled='+str(panel.query_enabled))
    show('调用前')
    t=Thread(target=lambda:out.append(s.handle(QueryOnceIntent(*I,event_id='one'))),daemon=True);t.start()
    try:
        assert q.entered.wait(2);show('预算0但在途')
        assert s.set_current(Current(I,('revoked',*I[1:]))).admitted;show('撤scope仍在途')
    finally:q.release.set();t.join(3)
    assert not t.is_alive() and len(out)==1
    show('返回后UNKNOWN')
    l=Ledger(p);print('账本:',l.c.execute('SELECT state,slot FROM ops').fetchone());l.close()
    print('环境: Python '+sys.version.split()[0]+' SQLite '+sqlite3.sqlite_version)
    print('usage=NOT_EXECUTED（无模型调用；仅Host查询桩）')
