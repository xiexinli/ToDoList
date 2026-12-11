"""12个测试方法，全部是合成快照断言，不是Android或后端认证测试。"""
import unittest
from dataclasses import replace, asdict
from ui_host import Snapshot, Phase, project

class UIProjectionTests(unittest.TestCase):
    def setUp(self):
        self.s = Snapshot(remaining=2, scope_approved=True)

    def test_01_restoring_does_not_auto_query(self):
        p = project(replace(self.s, phase=Phase.RESTORING))
        self.assertFalse(p.query_enabled)
        self.assertIn('不自动查询、不补额', p.detail)

    def test_02_storage_unavailable_fails_closed(self):
        for phase in (Phase.WAITING, Phase.CONFIRMED):
            p = project(replace(self.s, phase=phase, store_ok=False, finish_committed=True))
            self.assertEqual(p.title, '存储不可用')
            self.assertFalse(p.query_enabled)

    def test_03_unknown_budget_is_not_zero(self):
        for remaining in (None, -1, True, '2'):
            p = project(replace(self.s, remaining=remaining))
            self.assertEqual(p.title, '预算不可读')
            self.assertIn('次数：未知', p.detail)
            self.assertFalse(p.query_enabled)

    def test_04_unapproved_scope(self):
        p = project(replace(self.s, scope_approved=False))
        self.assertEqual(p.title, '查询未获批准')
        self.assertFalse(p.query_enabled)

    def test_05_waiting_requires_explicit_intent(self):
        p = project(self.s)
        self.assertTrue(p.query_enabled)
        self.assertIn('不重新生成', p.query_label)
        self.assertEqual(self.s.remaining, 2)

    def test_06_last_query_inflight_not_exhausted_result(self):
        p = project(replace(self.s, phase=Phase.QUERYING, remaining=0))
        self.assertEqual(p.title, '正在查询')
        self.assertFalse(p.query_enabled)
        self.assertIn('失败不退款', p.detail)

    def test_07_failed_query_with_budget(self):
        p = project(replace(self.s, phase=Phase.QUERY_FAILED))
        self.assertTrue(p.query_enabled)
        self.assertIn('仍待确认', p.title)
        self.assertIn('不退回', p.detail)

    def test_08_exhaustion_never_unlocks_generation(self):
        for phase in (Phase.WAITING, Phase.QUERY_FAILED, Phase.INSUFFICIENT):
            p = project(replace(self.s, phase=phase, remaining=0))
            self.assertEqual(p.title, '查询次数已用完')
            self.assertFalse(p.query_enabled)
            self.assertIn('不能再次生成或切云', p.detail)

    def test_09_stale_or_wrong_identity_not_terminal(self):
        cases = [replace(self.s, phase=Phase.STALE_RECEIPT),
                 replace(self.s, phase=Phase.CONFIRMED, identity_matches=False, finish_committed=True)]
        for s in cases:
            p = project(s)
            self.assertEqual(p.title, '回执不匹配')
            self.assertFalse(p.query_enabled)

    def test_10_commit_failure_and_insufficient_receipt(self):
        for phase in (Phase.COMMIT_FAILED, Phase.CONFIRMED):
            p = project(replace(self.s, phase=phase, finish_committed=False))
            self.assertEqual(p.title, '结束尚未落账')
            self.assertIn('不能显示已结束', p.detail)
        p = project(replace(self.s, phase=Phase.INSUFFICIENT))
        self.assertIn('404', p.detail)
        self.assertIn('仍待确认', p.title)

    def test_11_committed_terminal_only(self):
        p = project(replace(self.s, phase=Phase.CONFIRMED, remaining=0, finish_committed=True))
        self.assertEqual(p.title, '已确认结束')
        self.assertFalse(p.query_enabled)
        self.assertIn('成功提交账本', p.detail)

    def test_12_pure_hidden_and_accessibility(self):
        for phase in Phase:
            s = replace(self.s, phase=phase)
            before = asdict(s)
            p = project(s)
            hidden = project(replace(s, hidden=True))
            self.assertEqual(asdict(s), before)
            self.assertEqual(p, project(s))
            self.assertEqual(p.query_enabled, hidden.query_enabled)
            self.assertIn('不表示后端已结束', hidden.accessibility)
            self.assertIn(p.title, p.accessibility)
            self.assertIn('剩余查询次数', p.accessibility)
            self.assertEqual(set(asdict(p)), {'title','detail','query_label','query_enabled','dismiss_label','accessibility'})
        p = project(replace(self.s, phase=Phase.NO_PENDING))
        self.assertFalse(p.query_enabled)
        self.assertIn('不据此创建新生成', p.detail)

if __name__ == '__main__':
    unittest.main(verbosity=2)
