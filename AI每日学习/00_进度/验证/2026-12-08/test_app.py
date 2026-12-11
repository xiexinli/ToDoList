"""真实 FastAPI TestClient 校验；只用演示工单。"""
import asyncio
import unittest

from fastapi.testclient import TestClient
from app import app, get_analyzer

PAYLOAD = {"ticket_id": "demo-001", "text": "无法登录演示账号", "max_actions": 2}


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, raise_server_exceptions=False)
        self.client.__enter__()  # 显式执行 lifespan，不绕过依赖创建。

    def tearDown(self):
        app.dependency_overrides.clear()
        self.client.__exit__(None, None, None)

    def assert_invalid(self, patch, error_type, field):
        response = self.client.post("/v1/triage", json={**PAYLOAD, **patch})
        self.assertEqual(response.status_code, 422)
        self.assertTrue(any(e["type"] == error_type and e["loc"][-1] == field for e in response.json()["detail"]))

    def test_health_200(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok", "provider": "deterministic-demo"})
        self.assertEqual(self.client.get("/health").status_code, 200)

    def test_success_200(self):
        r = self.client.post("/v1/triage", json=PAYLOAD)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"ticket_id": "demo-001", "category": "account", "summary": PAYLOAD["text"], "actions": ["核查演示账号状态", "核查登录错误码"], "provider": "deterministic-demo"})

    def test_numeric_string_422(self):
        self.assert_invalid({"max_actions": "2"}, "int_type", "max_actions")

    def test_bool_is_not_int_422(self):
        self.assert_invalid({"max_actions": True}, "int_type", "max_actions")

    def test_extra_field_422(self):
        self.assert_invalid({"debug": True}, "extra_forbidden", "debug")

    def test_blank_after_trim_422(self):
        self.assert_invalid({"text": "   "}, "string_too_short", "text")

    def test_missing_field_422(self):
        r = self.client.post("/v1/triage", json={"ticket_id": "demo-001"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["detail"][0]["type"], "missing")

    def test_out_of_range_422(self):
        self.assert_invalid({"max_actions": 4}, "less_than_equal", "max_actions")

    def test_invalid_id_422(self):
        self.assert_invalid({"ticket_id": "customer-001"}, "string_pattern_mismatch", "ticket_id")

    def test_dependency_override(self):
        class FixedAnalyzer:
            async def triage(self, text, max_actions):
                return {"category": "general", "summary": "固定测试输出", "actions": ["人工复核"]}
        app.dependency_overrides[get_analyzer] = lambda: FixedAnalyzer()
        r = self.client.post("/v1/triage", json=PAYLOAD)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["summary"], "固定测试输出")

    def test_response_contract_error_500(self):
        class BrokenAnalyzer:
            async def triage(self, text, max_actions):
                return {"category": "unknown", "summary": "错误输出", "actions": ["人工复核"]}
        app.dependency_overrides[get_analyzer] = lambda: BrokenAnalyzer()
        self.assertEqual(self.client.post("/v1/triage", json=PAYLOAD).status_code, 500)

    def test_timeout_504(self):
        class SlowAnalyzer:
            async def triage(self, text, max_actions):
                await asyncio.sleep(2)
        app.dependency_overrides[get_analyzer] = lambda: SlowAnalyzer()
        r = self.client.post("/v1/triage", json=PAYLOAD)
        self.assertEqual(r.status_code, 504)
        self.assertEqual(r.json()["detail"], "演示分析器超时")

    def test_openapi_contract(self):
        schema = self.client.get("/openapi.json").json()
        models = schema["components"]["schemas"]
        self.assertFalse(models["TriageRequest"]["additionalProperties"])
        self.assertEqual(models["TriageRequest"]["properties"]["max_actions"]["type"], "integer")
        self.assertFalse(models["TriageResponse"]["additionalProperties"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
