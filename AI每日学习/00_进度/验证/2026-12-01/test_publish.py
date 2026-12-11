import unittest,sqlite3
from dataclasses import replace,FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event,Thread
from publish_host import OrderedSource,Publisher
from snapshot_host import Frame,read_frame
from ui_host import Snapshot,Phase
from ledger_host import Ledger,bootstrap_fixture
from budget_host import seed_budget_fixture
from flight_host import ShortQueryService
from intent_host import Current,QueryOnceIntent
from query_host import QueryStub
I=('op-1','account-A','sha256:fixture','backend-A:generation-1')
J=('op-2','account-B','sha256:other','backend-B:generation-2')
def frame(phase=Phase.WAITING,version=1,remaining=1,identity=I):
 return Frame(Snapshot(phase=phase,remaining=remaining,scope_approved=True),identity,version)
class Tests(unittest.TestCase):
 def setUp(self):
  self.box=[frame()];self.source=OrderedSource(I,lambda:self.box[0]);self.pub=Publisher();self.pub.bind(self.source)
 def packet(self,f):self.box[0]=f;return self.source.capture()
 def test_01_late_old_same_version_cannot_override_querying(self):
  a=self.packet(frame());b=self.packet(frame(Phase.QUERYING))
  self.assertEqual(self.pub.publish(b),'PUBLISHED');self.assertEqual(self.pub.publish(a),'REJECT_OLD_OR_DUPLICATE')
  self.assertEqual(self.pub.panel().title,'正在查询')
 def test_02_same_version_late_querying_cannot_revive_after_finish(self):
  a=self.packet(frame(Phase.QUERYING));b=self.packet(frame(remaining=0))
  self.pub.publish(b);self.pub.publish(a);self.assertEqual(self.pub.panel().title,'查询次数已用完')
 def test_03_two_threads_old_packet_delayed_after_new_publication(self):
  old=self.packet(frame());new=self.packet(frame(Phase.QUERYING));ready,release=Event(),Event();out=[]
  def worker():
   ready.set()
   if release.wait(2):out.append(self.pub.publish(old))
  t=Thread(target=worker,daemon=True);t.start()
  try:self.assertTrue(ready.wait(1));self.assertEqual(self.pub.publish(new),'PUBLISHED')
  finally:release.set();t.join(3)
  self.assertFalse(t.is_alive());self.assertEqual(out,['REJECT_OLD_OR_DUPLICATE']);self.assertEqual(self.pub.panel().title,'正在查询')
 def test_04_domain_switch_clears_old_panel_and_rejects_old_source(self):
  old=self.packet(frame());self.pub.publish(self.packet(frame()))
  other=OrderedSource(J,lambda:frame(identity=J));self.assertTrue(self.pub.bind(other));self.assertIsNone(self.pub.panel())
  self.assertEqual(self.pub.publish(old),'REJECT_SOURCE_OR_PACKET');self.assertIsNone(self.pub.panel())
  self.assertEqual(self.pub.publish(other.capture()),'PUBLISHED')
 def test_05_new_source_generation_even_same_identity(self):
  old=self.packet(frame());other=OrderedSource(I,lambda:frame())
  self.pub.bind(other);self.assertEqual(self.pub.publish(old),'REJECT_SOURCE_OR_PACKET')
 def test_06_duplicate_and_rebinding_same_source_do_not_reset(self):
  a=self.packet(frame());b=self.packet(frame(Phase.QUERYING));self.pub.publish(b)
  self.assertFalse(self.pub.bind(self.source));self.pub.publish(a);self.pub.publish(b)
  self.assertEqual(self.pub.panel().title,'正在查询')
 def test_07_issued_packet_cannot_be_relabelled_or_replaced(self):
  a=self.packet(frame());fake=replace(a,seq=100)
  self.assertEqual(self.pub.publish(fake),'REJECT_SOURCE_OR_PACKET')
  self.assertEqual(self.pub.publish(replace(a,frame=frame(Phase.CONFIRMED))),'REJECT_SOURCE_OR_PACKET')
  self.assertEqual(self.pub.publish(a),'PUBLISHED')
 def test_08_failed_fresh_read_clears_and_blocks_old_valid_packet(self):
  old=self.packet(frame());self.pub.publish(self.packet(frame(Phase.QUERYING)))
  failed=self.packet(None);self.assertEqual(self.pub.publish(failed),'CLEARED_INVALID_OR_STALE')
  self.assertIsNone(self.pub.panel());self.pub.publish(old);self.assertIsNone(self.pub.panel())
 def test_09_new_seq_lower_source_version_fails_closed(self):
  self.pub.publish(self.packet(frame(version=3)))
  self.assertEqual(self.pub.publish(self.packet(frame(version=2))),'CLEARED_INVALID_OR_STALE')
  self.assertIsNone(self.pub.panel())
  self.assertEqual(self.pub.publish(self.packet(frame(version=-1))),'CLEARED_INVALID_OR_STALE')
 def test_10_identity_mismatch_and_untrusted_input_fail_closed(self):
  self.assertEqual(self.pub.publish(self.packet(frame(identity=J))),'CLEARED_INVALID_OR_STALE')
  self.assertIsNone(self.pub.panel());self.assertEqual(self.pub.publish({'seq':999}),'REJECT_SOURCE_OR_PACKET')
  unbound=Publisher();bad=replace(self.packet(frame()),source=None)
  self.assertEqual(unbound.publish(bad),'REJECT_SOURCE_OR_PACKET')
 def test_11_immutable_packet_panel_and_reader_error(self):
  p=self.packet(frame());self.pub.publish(p)
  with self.assertRaises(FrozenInstanceError):p.seq=3
  with self.assertRaises(FrozenInstanceError):self.pub.panel().title='新'
  def error():raise OSError('fixture')
  other=OrderedSource(I,error);self.pub.bind(other);self.pub.publish(other.capture());self.assertIsNone(self.pub.panel())
 def test_12_real_service_fresh_capture_does_not_query_or_refund(self):
  with TemporaryDirectory() as d:
   p=Path(d)/'fixture.db';bootstrap_fixture(p);l=Ledger(p);self.assertTrue(l.reserve(I));seed_budget_fixture(l,I,1);l.close()
   q=QueryStub([{'http':404}]);svc=ShortQueryService(p,Current(I,I),q);source=OrderedSource(I,lambda:read_frame(svc));pub=Publisher();pub.bind(source)
   old=source.capture();self.assertEqual(q.calls,[])
   self.assertTrue(svc.handle(QueryOnceIntent(*I,event_id='explicit')).admitted)
   new=source.capture();pub.publish(new);pub.publish(old);self.assertEqual(pub.panel().title,'查询次数已用完');self.assertEqual(len(q.calls),1)
   l=Ledger(p);self.assertEqual(l.c.execute('SELECT state,slot FROM ops').fetchone(),('UNKNOWN',1));self.assertEqual(l.c.execute('SELECT remaining FROM query_budget').fetchone(),(0,));l.close()
if __name__=='__main__':unittest.main(verbosity=2)
