"""工单分流 POC：真实 HTTP 框架，确定性分析器，不调用 LLM。"""
import asyncio
from contextlib import asynccontextmanager
from typing import List, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field


class Contract(BaseModel):
    # 拒绝偷偷转型和额外字段；字符串先去掉首尾空白。
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)


class TriageRequest(Contract):
    ticket_id: str = Field(pattern=r"^demo-[0-9]{3}$")
    text: str = Field(min_length=1, max_length=2000)
    max_actions: int = Field(default=2, ge=1, le=3)


class TriageResponse(Contract):
    ticket_id: str = Field(pattern=r"^demo-[0-9]{3}$")
    category: Literal["account", "network", "general"]
    summary: str = Field(min_length=1, max_length=80)
    actions: List[str] = Field(min_length=1, max_length=3)
    provider: Literal["deterministic-demo"]


class HealthResponse(Contract):
    status: Literal["ok"]
    provider: Literal["deterministic-demo"]


class DemoAnalyzer:
    async def triage(self, text: str, max_actions: int) -> dict:
        # 仅模拟可 await 的远程 I/O 等待；不是模型效果或吞吐基准。
        await asyncio.sleep(0.05)
        category = "account" if "登录" in text else "network" if "网络" in text else "general"
        actions = {
            "account": ["核查演示账号状态", "核查登录错误码", "提交人工复核"],
            "network": ["核查网络连接", "记录演示请求错误码", "提交人工复核"],
            "general": ["补充问题复现步骤", "记录期望行为", "提交人工复核"],
        }
        return {"category": category, "summary": text[:80], "actions": actions[category][:max_actions]}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 应用生命周期只创建一次依赖；以后可替换为拥有连接池的适配器。
    app.state.analyzer = DemoAnalyzer()
    yield
    del app.state.analyzer


app = FastAPI(title="工单分流教学服务", version="0.1.0", lifespan=lifespan)


async def get_analyzer(request: Request) -> DemoAnalyzer:
    return request.app.state.analyzer


@app.get("/health", response_model=HealthResponse)
async def health():
    # 仅证明进程活着，不证明模型/数据库已就绪。
    return {"status": "ok", "provider": "deterministic-demo"}


@app.post("/v1/triage", response_model=TriageResponse)
async def triage(body: TriageRequest, analyzer: DemoAnalyzer = Depends(get_analyzer)):
    try:
        result = await asyncio.wait_for(analyzer.triage(body.text, body.max_actions), timeout=0.5)
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail="演示分析器超时")
    # 输出也交给 Pydantic 校验；错输出是服务端错误，不冒充请求 422。
    return {**result, "ticket_id": body.ticket_id, "provider": "deterministic-demo"}
