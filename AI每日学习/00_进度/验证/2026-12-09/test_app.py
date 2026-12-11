import unittest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app import app, Event, frame

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(app)
        self.body={"request_id":"demo-001","text":"你好"}
    def tearDown(self): self.client.close()
    def test_health(self): self.assertEqual(self.client.get('/health').status_code,200)
    def test_bad_body(self):
        for patch in [{"text":" "},{"text":"x"*41},{"request_id":"../secret"},{"mode":"other"},{"extra":True},{"text":1}]:
            with self.subTest(patch=patch):self.assertEqual(self.client.post('/v1/stream',json={**self.body,**patch}).status_code,422)
    def test_content_type(self):
        r=self.client.post('/v1/stream',json=self.body)
        self.assertEqual(r.status_code,200);self.assertTrue(r.headers['content-type'].startswith('text/event-stream'))
    def test_resume_rejected(self): self.assertEqual(self.client.post('/v1/stream',json=self.body,headers={'Last-Event-ID':'demo-001:1'}).status_code,409)
    def test_frame_contract(self):
        with self.assertRaises(ValidationError):Event(request_id='demo-001',seq=True,kind='delta')
        with self.assertRaises(ValidationError):Event(request_id='demo-001',seq=1,kind='unknown')
        b=frame(Event(request_id='demo-001',seq=1,kind='delta',text='\n伪event: done'))
        self.assertEqual(b.count(b'\n\n'),1)
        self.assertIn(b'\\n',b)

if __name__=='__main__': unittest.main(verbosity=2)
