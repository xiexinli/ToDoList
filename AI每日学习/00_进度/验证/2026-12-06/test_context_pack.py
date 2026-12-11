import json
import tempfile
import unittest
from pathlib import Path
from context_pack import build, seed, CHECKPOINT, BudgetError


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        seed(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_progressive_loading_and_budget(self):
        text, report = build(self.root, 'order-support', CHECKPOINT, 1600,
                             ['references/api.md', 'references/history.md', 'references/api.md'])
        self.assertNotIn('UNSELECTED_BODY', text)
        self.assertEqual(report['loaded'], ['order-support/references/api.md'])
        self.assertEqual(report['skipped'], ['references/history.md'])
        self.assertEqual(report['used'], len(text))
        self.assertLessEqual(len(text), 1600)
        self.assertEqual(json.loads(text)['checkpoint'], CHECKPOINT)

    def test_mandatory_over_budget_fails_without_truncation(self):
        with self.assertRaises(BudgetError):
            build(self.root, 'order-support', CHECKPOINT, 50)

    def test_missing_source_and_unknown_skill_fail(self):
        bad = dict(CHECKPOINT, facts=[{'text': '无来源断言', 'status': '待确认'}])
        with self.assertRaises(ValueError):
            build(self.root, 'order-support', bad, 1600)
        with self.assertRaises(ValueError):
            build(self.root, 'unknown', CHECKPOINT, 1600)

    def test_traversal_and_external_symlink_fail(self):
        with self.assertRaises(ValueError):
            build(self.root, 'order-support', CHECKPOINT, 1600, ['../release-check/SKILL.md'])
        with tempfile.TemporaryDirectory() as outside:
            p = Path(outside) / 'outside.md'
            p.write_text('不能读目录外资料', encoding='utf-8')
            (self.root / 'order-support/references/link.md').symlink_to(p)
            with self.assertRaises(ValueError):
                build(self.root, 'order-support', CHECKPOINT, 1600, ['references/link.md'])


    def test_internal_symlink_reference_also_rejected(self):
        ref = self.root / 'order-support/references/api.md'
        (ref.parent / 'alias.md').symlink_to(ref)
        with self.assertRaises(ValueError):
            build(self.root, 'order-support', CHECKPOINT, 1600, ['references/alias.md'])

    def test_metadata_length_limit(self):
        path = self.root / 'release-check/SKILL.md'
        path.write_text('---\nname: release-check\ndescription: ' + 'x'*1025 + '\n---\nbody', encoding='utf-8')
        with self.assertRaises(ValueError):
            build(self.root, 'order-support', CHECKPOINT, 1600)

    def test_checkpoint_types_and_boolean_budget_rejected(self):
        for bad in [dict(CHECKPOINT, constraints='not a list'), dict(CHECKPOINT, task=True),
                    dict(CHECKPOINT, pending=[]), dict(CHECKPOINT, facts=[{'text': 'x','source':1,'status':'pending'}])]:
            with self.assertRaises(ValueError):
                build(self.root, 'order-support', bad, 1600)
        with self.assertRaises(ValueError):
            build(self.root, 'order-support', CHECKPOINT, True)

    def test_inputs_unchanged_and_explicit_selection(self):
        old = json.dumps(CHECKPOINT,ensure_ascii=False)
        files = {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        text, _ = build(self.root, 'release-check', CHECKPOINT, 1600)
        self.assertIn('UNSELECTED_BODY', text)  # 这次显式选了发布技能，允许读其正文。
        self.assertNotIn('references/api.md', text)
        self.assertEqual(old,json.dumps(CHECKPOINT,ensure_ascii=False))
        self.assertEqual(files,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})


if __name__ == '__main__':
    unittest.main(verbosity=2)
