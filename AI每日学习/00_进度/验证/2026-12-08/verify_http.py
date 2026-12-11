"""启动真实 Uvicorn，使用 loopback HTTP 请求，结束后回收子进程。"""
import asyncio
import json
import socket
import subprocess
import sys
import time
from pathlib import Path
import httpx

HERE = Path(__file__).resolve().parent
payload = {"ticket_id": "demo-001", "text": "无法登录演示账号", "max_actions": 2}
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
base = f"http://127.0.0.1:{port}"
with (HERE / "uvicorn.log").open("w", encoding="utf-8") as log:
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)], cwd=str(HERE), stdout=log, stderr=log)
    try:
        # 仅在本测试中轮询服务就绪；不把固定睡眠当成成功。
        with httpx.Client(base_url=base, trust_env=False, timeout=2) as client:
            deadline = time.monotonic() + 10
            while True:
                if proc.poll() is not None:
                    raise RuntimeError("服务提前退出，请检查 uvicorn.log")
                try:
                    health = client.get("/health")
                    if health.status_code == 200:
                        break
                except httpx.ConnectError:
                    pass
                if time.monotonic() >= deadline:
                    raise TimeoutError("服务启动超时")
                time.sleep(0.05)
            print("GET /health", health.status_code, json.dumps(health.json(), ensure_ascii=False))
            r = client.post("/v1/triage", json=payload)
            assert r.status_code == 200
            print("POST /v1/triage", r.status_code, json.dumps(r.json(), ensure_ascii=False))
            for name, patch in [("数字字符串", {"max_actions": "2"}), ("额外字段", {"debug": True})]:
                r = client.post("/v1/triage", json={**payload, **patch})
                assert r.status_code == 422
                print(name, r.status_code, json.dumps(r.json(), ensure_ascii=False))
            schema = client.get("/openapi.json")
            assert schema.status_code == 200
            assert schema.json()["components"]["schemas"]["TriageRequest"]["additionalProperties"] is False
            print("GET /openapi.json", schema.status_code, "请求/响应模型可读取")
            assert client.get("/docs").status_code == 200
            print("GET /docs 200")
        async def concurrent():
            async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=2) as client:
                start = time.perf_counter()
                responses = await asyncio.gather(*[client.post("/v1/triage", json={**payload, "ticket_id": f"demo-{i:03d}"}) for i in range(5)])
                elapsed = time.perf_counter() - start
                assert all(r.status_code == 200 for r in responses)
                assert [r.json()["ticket_id"] for r in responses] == [f"demo-{i:03d}" for i in range(5)]
                print("5个并发请求", [r.status_code for r in responses], f"实测耗时={elapsed:.3f}s（演示I/O，不是模型性能）")
        asyncio.run(concurrent())
        print("HTTP验证 PASS")
    finally:
        proc.terminate()
        proc.wait(timeout=5)
        print("Uvicorn子进程已回收，退出码", proc.returncode)
