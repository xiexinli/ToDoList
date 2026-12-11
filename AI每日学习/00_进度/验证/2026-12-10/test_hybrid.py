import json
import math
import sqlite3
import tempfile
import unittest
from pathlib import Path
from demo import fixtures
from hybrid import Store, parse, tokens, demo_vector


class HybridTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="hybrid-tests-")
        self.root = Path(self.tmp.name)
        self.paths = fixtures(self.root)
        self.store = Store(self.root / "test.sqlite3")
        for p in self.paths:
            self.store.ingest(p)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_fts5_is_real(self):
        sql = self.store.db.execute("SELECT sql FROM sqlite_master WHERE name='search'").fetchone()[0]
        self.assertIn("fts5", sql)
        self.assertGreater(self.store.db.execute("SELECT count(*) FROM search WHERE search MATCH '退款'").fetchone()[0], 0)

    def test_markdown_provenance_and_code_exclusion(self):
        c = parse(self.paths[0]); self.assertEqual(len(c), 2)
        self.assertEqual(c[0].locator, "L2-L2")
        self.assertEqual(c[0].source, "policy.md")
        self.assertIn("售后规则", c[0].text)
        self.assertNotIn("https://", c[0].text)
        self.assertNotIn("SECRET_NOT_INDEXED", " ".join(x.text for x in c))

    def test_csv_bom_multiline_and_trim(self):
        c = parse(self.paths[1]); self.assertEqual(len(c), 2)
        self.assertEqual(c[0].locator, "record:refund")
        self.assertNotIn("\n", c[0].text)
        self.assertTrue(c[0].text.startswith("如何退钱 在订单页"))

    def test_cjk_and_nfkc_tokenization(self):
        self.assertEqual(tokens("退款规则 ＳＳＥ"), ["退款", "款规", "规则", "sse"])

    def test_vectors_are_explicit_and_normalized(self):
        self.assertEqual(demo_vector("退钱"), demo_vector("refund"))
        self.assertAlmostEqual(sum(x*x for x in demo_vector("退款物流")), 1)
        self.assertEqual(demo_vector("未知主题"), [0.0]*4)

    def test_idempotent_reingest(self):
        before = [tuple(r) for r in self.store.db.execute("SELECT * FROM chunks ORDER BY id")]
        for p in self.paths: self.store.ingest(p)
        after = [tuple(r) for r in self.store.db.execute("SELECT * FROM chunks ORDER BY id")]
        self.assertEqual(before, after)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM search").fetchone()[0], 4)

    def test_source_replacement_removes_old_fts(self):
        self.paths[0].write_text("# 新规则\n密码重置找管理员。\n", encoding="utf-8")
        self.store.ingest(self.paths[0])
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM search WHERE search MATCH '退款'").fetchone()[0], 0)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM chunks WHERE source='policy.md'").fetchone()[0], 1)

    def test_persistence_after_reopen(self):
        expected = self.store.retrieve("退款")
        self.store.close(); self.store = Store(self.root / "test.sqlite3")
        self.assertEqual(self.store.retrieve("退款"), expected)

    def test_hybrid_union_and_rrf_formula(self):
        hits = self.store.retrieve("退款")
        self.assertEqual(hits[0]["source"], "policy.md")
        self.assertIn("lexical", hits[0]["ranks"])
        self.assertIn("demo_vector", hits[0]["ranks"])
        faq = next(h for h in hits if h["source"] == "faq.csv")
        self.assertNotIn("lexical", faq["ranks"])
        for h in hits:
            self.assertEqual(h["rrf"], round(sum(1/(60+r) for r in h["ranks"].values()), 6))

    def test_exact_query_and_no_match(self):
        self.assertEqual(self.store.retrieve("退钱")[0]["locator"], "record:refund")
        self.assertEqual(self.store.retrieve("不存在主题"), [])
        self.assertEqual(self.store.retrieve(" \n "), [])

    def test_untrusted_query_is_literal(self):
        hits = self.store.retrieve('退款" OR 1=1 --')
        self.assertTrue(hits)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM chunks").fetchone()[0], 4)
        self.assertFalse(any("物流" in h["text"] for h in hits))

    def test_invalid_csv_keeps_previous_index(self):
        before = self.store.retrieve("退钱")
        self.paths[1].write_text("id,question,answer\nx,a,b\nx,c,d\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "DUPLICATE"): self.store.ingest(self.paths[1])
        self.assertEqual(self.store.retrieve("退钱"), before)

    def test_bad_csv_header_and_short_row(self):
        p = self.root / "bad.csv"
        for content in ("question,answer\na,b\n", "id,question,answer\nx,a\n"):
            p.write_text(content, encoding="utf-8")
            with self.assertRaises(ValueError): parse(p)

    def test_unclosed_fence_and_format_rejection(self):
        p = self.root / "bad.md"; p.write_text("```\nunclosed", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "UNCLOSED"): parse(p)
        with self.assertRaisesRegex(ValueError, "UNSUPPORTED_FORMAT"): parse(self.root / "scan.pdf")

    def test_budgets(self):
        p = self.root / "big.md"; p.write_text("a"*1201, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "CHUNK_BUDGET"): parse(p)
        with self.assertRaisesRegex(ValueError, "BAD_QUERY"): self.store.retrieve("a"*101)
        with self.assertRaisesRegex(ValueError, "BAD_LIMIT"): self.store.retrieve("退款", limit=6, window=5)

    def test_transaction_rollback(self):
        before = self.store.retrieve("退款")
        self.store.db.execute("CREATE TRIGGER reject_insert BEFORE INSERT ON chunks "
                              "BEGIN SELECT RAISE(ABORT, 'fixture insert failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.store.ingest(self.paths[0])
        self.assertEqual(self.store.retrieve("退款"), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
