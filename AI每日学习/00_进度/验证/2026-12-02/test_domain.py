import unittest
from dataclasses import replace
from threading import Thread,Event
from pathlib import Path
from tempfile import TemporaryDirectory
from domain_host import Domain,DomainGate
from publish_host import OrderedSource
from snapshot_host import Frame,read_frame
from flight_host import ShortQueryService
from intent_host import Current
from query_host import QueryStub
from ui_host import Snapshot
from ledger_host import Ledger,bootstrap_fixture
from budget_host import seed_budget_fixture
A=('op-A','account-A','sha256:A','backend-A:g1')
B=('op-B','account-B','sha256:B','backend-B:g2')
def make_frame(i):return Frame(Snapshot(remaining=1 if i==A else 2,scope_approved=True),i,1)
class Tests(unittest.TestCase):
 def setUp(self):
  self.auth=[Domain(A,object())];self.calls=[];self.sources=[]
  def factory(d):
   self.calls.append(d);s=OrderedSource(d.identity,lambda:make_frame(d.identity));self.sources.append(s);return s
  self.factory=factory;self.g=DomainGate(lambda:self.auth[0],factory);self.assertEqual(self.g.switch(),'BOUND')
 def shown(self):
  self.assertEqual(self.g.publish(self.g.capture()),'PUBLISHED');self.assertIsNotNone(self.g.panel())
 def test_01_correct_approved_domain_selected_without_ui_account(self):
  self.shown();self.assertEqual(self.calls[-1].identity,A)
  with self.assertRaises(TypeError):self.g.switch(B)
 def test_02_switch_to_B_clears_before_new_packet(self):
  self.shown();self.auth[0]=Domain(B,object());self.assertEqual(self.g.switch(),'BOUND')
  self.assertIsNone(self.g.panel());self.shown();self.assertEqual(self.calls[-1].identity,B);self.assertIn("剩余查询次数：2",self.g.panel().detail)
 def test_03_delayed_old_A_packet_rejected_by_thread(self):
  old=self.g.capture();ready,release=Event(),Event();out=[]
  def later():
   ready.set()
   if release.wait(2):out.append(self.g.publish(old))
  t=Thread(target=later,daemon=True);t.start()
  try:
   self.assertTrue(ready.wait(1));self.auth[0]=Domain(B,object());self.g.switch();self.shown()
  finally:release.set();t.join(3)
  self.assertFalse(t.is_alive());self.assertEqual(out,['REJECT_OLD_DOMAIN_PACKET']);self.assertIsNotNone(self.g.panel());self.assertIn('剩余查询次数：2',self.g.panel().detail)
 def test_04_A_to_B_to_A_new_source_rejects_original_A(self):
  old=self.g.capture();first=self.sources[0]
  self.auth[0]=Domain(B,object());self.g.switch();self.auth[0]=Domain(A,object());self.g.switch()
  self.assertIsNot(self.sources[-1],first);self.assertEqual(self.g.publish(old),'REJECT_OLD_DOMAIN_PACKET')
 def test_05_logout_or_unapproved_domain_clears_display(self):
  for d in (None,Domain(A,object(),approved=False),{'identity':A,'approved':True}):
   self.shown();self.auth[0]=d;self.assertIsNone(self.g.panel())
   self.assertEqual(self.g.switch(),'CLEARED_NO_APPROVED_DOMAIN');self.assertIsNone(self.g.capture())
   self.auth[0]=Domain(A,object());self.g.switch()
 def test_06_implicit_authority_change_not_adopted_without_switch(self):
  self.shown();self.auth[0]=Domain(B,object());self.assertIsNone(self.g.panel());self.assertIsNone(self.g.capture())
  self.assertEqual(self.calls[-1].identity,A);self.assertEqual(self.g.switch(),'BOUND')
 def test_07_factory_error_or_wrong_identity_clears_old_panel(self):
  self.shown()
  def bad(d):raise OSError('fixture')
  self.g._factory=bad;self.assertEqual(self.g.switch(),'CLEARED_BIND_FAILED');self.assertIsNone(self.g.panel())
  self.g._factory=lambda d:OrderedSource(B,lambda:make_frame(B))
  self.assertEqual(self.g.switch(),'CLEARED_WRONG_OR_REUSED_SOURCE');self.assertIsNone(self.g.panel())
 def test_08_source_reuse_for_new_domain_rejected(self):
  first=self.sources[0];self.shown();self.auth[0]=Domain(A,object());self.g._factory=lambda d:first
  self.assertEqual(self.g.switch(),'CLEARED_WRONG_OR_REUSED_SOURCE');self.assertIsNone(self.g.panel())
 def test_09_authority_changes_during_factory_or_capture_discarded(self):
  def changes(d):
   self.auth[0]=Domain(B,object());return OrderedSource(A,lambda:make_frame(A))
  self.g._factory=changes;self.assertEqual(self.g.switch(),'CLEARED_DOMAIN_CHANGED');self.assertIsNone(self.g.panel())
  self.auth[0]=Domain(A,object())
  def factory(d):
   def reader():self.auth[0]=Domain(B,object());return make_frame(A)
   return OrderedSource(A,reader)
  self.g._factory=factory;self.g.switch();self.assertIsNone(self.g.capture());self.assertIsNone(self.g.panel())
 def test_10_old_packet_cannot_be_relabelled_as_new_source(self):
  old=self.g.capture();self.auth[0]=Domain(B,object());self.g.switch()
  fake=replace(old,source=self.sources[-1],seq=999)
  self.assertEqual(self.g.publish(fake),'REJECT_SOURCE_OR_PACKET');self.assertIsNone(self.g.panel())
 def test_11_old_panel_reference_not_erased_memory(self):
  self.shown();old=self.g.panel();self.auth[0]=Domain(B,object());self.g.switch()
  self.assertIsNone(self.g.panel());self.assertIsNotNone(old) # 不冒称旧对象/缓存已经擦除。
 def test_12_switch_has_no_ledger_mutation_or_query(self):
  with TemporaryDirectory() as d:
   services={};paths={};before={};queries={}
   for n,i in [('A',A),('B',B)]:
    p=Path(d)/(n+'.db');bootstrap_fixture(p);l=Ledger(p);self.assertTrue(l.reserve(i));seed_budget_fixture(l,i,2);l.close()
    q=QueryStub([]);services[i]=ShortQueryService(p,Current(i,i),q);queries[i]=q;paths[i]=p;before[i]=p.read_bytes()
   def factory(domain):
    return OrderedSource(domain.identity,lambda:read_frame(services[domain.identity]))
   gate=DomainGate(lambda:self.auth[0],factory);self.assertEqual(gate.switch(),'BOUND')
   self.assertEqual(gate.publish(gate.capture()),'PUBLISHED')
   self.auth[0]=Domain(B,object());self.assertEqual(gate.switch(),'BOUND');self.assertIsNone(gate.panel())
   self.assertEqual(gate.publish(gate.capture()),'PUBLISHED')
   for i in (A,B):
    self.assertEqual(queries[i].calls,[]);self.assertEqual(paths[i].read_bytes(),before[i])
    l=Ledger(paths[i]);self.assertEqual(l.c.execute('SELECT state,slot FROM ops').fetchone(),('UNKNOWN',1));self.assertEqual(l.c.execute('SELECT remaining FROM query_budget').fetchone(),(2,));l.close()
if __name__=='__main__':unittest.main(verbosity=2)
