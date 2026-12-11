import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app import connect, create_app
from fixtures import seed


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='tenant-test-')
        self.path = Path(self.tmp.name) / 'demo.db'
        self.keys = seed(self.path)
        self.client = TestClient(create_app(self.path))
        self.client.post('/notes', headers=self.h('b'), json={'id':'note-001','text':'B only'})

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def h(self, who='a'):
        return {'X-API-Key': self.keys[who]}

    def make_a(self):
        return self.client.post('/notes', headers=self.h(), json={'id':'note-001','text':'A only'})

    def test_01_missing_key(self):
        r=self.client.get('/notes');self.assertEqual(r.status_code,401)
        self.assertEqual(r.headers['www-authenticate'],'APIKey')
    def test_02_invalid_key(self):
        self.assertEqual(self.client.get('/notes',headers={'X-API-Key':'invalid'}).status_code,401)
    def test_03_expired_key(self):
        self.assertEqual(self.client.get('/notes',headers=self.h('expired')).status_code,401)
    def test_04_revoked_key(self):
        self.assertEqual(self.client.get('/notes',headers=self.h('revoked')).status_code,401)
    def test_05_reader_cannot_write(self):
        self.assertEqual(self.client.post('/notes',headers=self.h('reader'),json={'id':'note-002','text':'x'}).status_code,403)
    def test_06_scope_allows_read(self):
        self.make_a();r=self.client.get('/notes/note-001',headers=self.h('reader'))
        self.assertEqual(r.status_code,200);self.assertEqual(r.json()['text'],'A only')
    def test_07_cross_tenant_get_is_404(self):
        self.assertEqual(self.client.get('/notes/note-001',headers=self.h()).status_code,404)
    def test_08_cross_tenant_list_empty(self):
        self.assertEqual(self.client.get('/notes',headers=self.h()).json(),[])
    def test_09_cross_tenant_patch_no_effect(self):
        self.assertEqual(self.client.patch('/notes/note-001',headers=self.h(),json={'state':'closed'}).status_code,404)
        self.assertEqual(self.client.get('/notes/note-001',headers=self.h('b')).json()['state'],'open')
    def test_10_cross_tenant_delete_no_effect(self):
        self.assertEqual(self.client.delete('/notes/note-001',headers=self.h()).status_code,404)
        self.assertEqual(self.client.get('/notes/note-001',headers=self.h('b')).status_code,200)
    def test_11_same_id_isolated(self):
        self.assertEqual(self.make_a().status_code,201)
        self.assertEqual(self.client.get('/notes/note-001',headers=self.h()).json()['text'],'A only')
        self.assertEqual(self.client.get('/notes/note-001',headers=self.h('b')).json()['text'],'B only')
    def test_12_tenant_header_rejected(self):
        h=self.h();h['X-Tenant-ID']='b'
        self.assertEqual(self.client.get('/notes',headers=h).status_code,400)
    def test_13_tenant_query_rejected(self):
        self.assertEqual(self.client.get('/notes?tenant_id=b',headers=self.h()).status_code,400)
    def test_14_tenant_body_rejected(self):
        self.assertEqual(self.client.post('/notes',headers=self.h(),json={'id':'note-002','text':'x','tenant_id':'b'}).status_code,422)
    def test_15_state_closed_cannot_reopen(self):
        self.make_a();url='/notes/note-001'
        self.assertEqual(self.client.patch(url,headers=self.h(),json={'state':'closed'}).status_code,200)
        self.assertEqual(self.client.patch(url,headers=self.h(),json={'state':'open'}).status_code,409)
        self.assertEqual(self.client.get(url,headers=self.h()).json()['state'],'closed')
    def test_16_duplicate_409(self):
        self.make_a();self.assertEqual(self.make_a().status_code,409)
    def test_17_recreate_app_keeps_state(self):
        self.make_a();self.client.patch('/notes/note-001',headers=self.h(),json={'state':'closed'})
        with TestClient(create_app(self.path)) as client:
            self.assertEqual(client.get('/notes/note-001',headers=self.h()).json()['state'],'closed')
    def test_18_key_digest_not_plaintext(self):
        db=connect(self.path)
        try:
            digests=[r[0] for r in db.execute('SELECT digest FROM api_keys')]
            self.assertNotIn(self.keys['a'],digests)
            self.assertIn(hashlib.sha256(self.keys['a'].encode()).hexdigest(),digests)
        finally:db.close()
    def test_19_revoke_after_use(self):
        self.assertEqual(self.client.get('/notes',headers=self.h()).status_code,200)
        db=connect(self.path)
        with db:db.execute('UPDATE api_keys SET revoked=1 WHERE subject=?',('fixture-a',))
        db.close()
        self.assertEqual(self.client.get('/notes',headers=self.h()).status_code,401)
    def test_20_delete_own_only(self):
        self.make_a();self.assertEqual(self.client.delete('/notes/note-001',headers=self.h()).status_code,204)
        self.assertEqual(self.client.get('/notes/note-001',headers=self.h('b')).status_code,200)
    def test_21_invalid_payload(self):
        for body in [{'id':'bad','text':'x'},{'id':'note-002','text':'  '},{'id':'note-002','text':123}]:
            with self.subTest(body=body):
                self.assertEqual(self.client.post('/notes',headers=self.h(),json=body).status_code,422)
    def test_22_sql_literal_id(self):
        self.assertEqual(self.client.get('/notes/%27%20OR%201=1--',headers=self.h()).status_code,404)

if __name__=='__main__':unittest.main(verbosity=2)
