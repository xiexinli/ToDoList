# 2026-12-08（周二）· FastAPI异步工程骨架与Pydantic数据契约

## 0 速览（30 秒读完）
- 今日主题：把“能调用工具的脚本”变成客户端敢接的 HTTP 服务——先做异步入口与双向数据契约。
- 所属轨道与技能定位：轨道 3 · M2-01 Python AI 后端 / 适应能力：把 AI 能力交付为可集成、可替换的服务。
- 学完你能做到：交付一个真实 FastAPI 工单分流 POC，带健康检查、严格请求/响应模型、依赖注入和自动验证。
- 预计时长：2 小时（概念 25 / 代码 45 / 动手 20 / 动态 20 / 收尾 10）。
- 承接与止步：M1 已完成；今天不是再讲 Handoff，不调用真实模型、不读凭据，不提前扩展 SSE、鉴权、持久化或任务队列。

## 1 概念精讲（25 min）

### 一句话定义
**FastAPI 把异步 Python 函数变成 HTTP 接口；Pydantic 把“前后端约定”变成运行时可检查的数据契约。** 类型注解不是只给编辑器看：请求进入业务函数前要校验，结果发给客户端前还要校验。

### 为什么现在必须懂（业务与岗位视角）
昨天的 Handoff 解决“职责怎么交接”，今天解决“业务系统怎么接入”。客户往往已有 Android、Web 或内部工单系统，不会替你执行一段 Python 脚本。FDE 需要交付稳定的 URL、明确字段、错误码和启动方法，让客户端、QA 与运维各自能接着干。

对你而言，不缺 UI 能力，缺的是服务端这条可交付边界：**客户端发什么 → 服务端什么时候拒绝 → 成功响应长什么样 → 服务依赖怎样替换。** 先把这条线建立起来，接模型只是后续替换适配器，而不是让所有路由跟 SDK 耦合。

### 关键机制：理解三层，别把所有东西塞进路由
```text
Android / Web / 工单系统
        │ POST /v1/triage，JSON
        ▼
[FastAPI 请求解析 + TriageRequest 校验]
        ├─ 类型错/缺字段/越界/额外字段 → 422，业务函数不执行
        ▼
[依赖注入 get_analyzer] ← lifespan 在启动时创建分析器
        ▼
[async 路由 await 分析器]
        ├─ 分析器等待超过预算 → 504
        ▼
[TriageResponse 校验 + JSON 序列化]
        ├─ 服务返回违反契约的数据 → 500（服务端缺陷）
        ▼
客户端拿到稳定 DTO，而不是 SDK 原始返回对象
```

1. **`async def` 的价值在等待期间让出事件循环。** `await asyncio.sleep(...)`、支持异步的 HTTP/数据库调用会把等待时间让给其他请求；CPU 密集计算不会因为加上 `async` 就变快。同步阻塞库可放同步 `def` 路由/依赖（FastAPI 放入线程池），或显式移交工作线程；千万别在异步路由中直接 `time.sleep()`。你自己调用的普通函数不会自动被 FastAPI 转移到线程池。参见 [FastAPI 官方异步说明](https://fastapi.tiangolo.com/async/)。
2. **请求模型与响应模型分开。** 请求需要限制用户能传什么；响应需要承诺用户能拿到什么。今天 `strict=True` 拒绝 `"2"` 冒充整数和 `true` 冒充计数；`extra="forbid"` 让多写的字段显式失败。去空白与长度约束解决“全是空格但形式非空”。严格校验不是鉴权、脱敏或自动证明业务正确。
3. **依赖注入不是装饰，而是可替换接缝。** 路由只知道“能异步分流的分析器”；`Depends(get_analyzer)` 负责拿到它，测试用 `dependency_overrides` 换成固定、错误或超时实现。`lifespan` 管理应用级创建/清理；以后接异步客户端可在这里创建连接池并关闭。本例没有真实连接池。
4. **`response_model` 也是边界。** 它会校验和序列化结果，通常还能按模型过滤输出；今天输出模型同样拒绝额外字段，选择“错字段直接暴露为服务端缺陷”，不依赖静默过滤掩盖错误。客户端错误是 422，分析器返回非法 `category` 是 500，超时是 504，不能都包装成成功 200。
5. **OpenAPI 是可交接产物，但不完全代替运行时测试。** `/openapi.json` 可表达整数、枚举、必填、长度及额外字段约束；“是否允许把数字字符串转成整数”等运行时细节仍要用边界请求证明。今天只检查 schema，不做代码生成或客户端联调。

### 常见误区
- 很多人以为“写 `async` 就支持高并发”，其实**异步函数里混入阻塞 I/O 仍会卡住事件循环**；本讲模拟等待只是观察异步调度，不是性能压测。
- 很多人以为“Python 标注 `int` 就天然拒绝字符串”，其实 Pydantic 默认可能转型；要明确配置 strict，并实际发 `"2"`、`true` 验证。
- 很多人以为“422 和 500 都是请求没成功”，其实**修复责任不同**：422 让客户端定位字段，500 排查服务输出契约；不要让端上无脑重试两者。

### 📝 我的复述（留空，自己写）


## 2 实战代码（45 min）

### 场景：接入现有工单页面的分流 POC
输入演示工单编号、问题文本和建议条数，返回类别、短摘要及处理建议。HTTP 框架、Pydantic 校验、Uvicorn 服务都是真实运行；**业务分析器是确定性关键词规则，50 ms 等待也是模拟 I/O，不是 LLM。** 建议只是文字，不执行账号操作或任何业务写入。

### 环境与依赖
- 本机 macOS，`/usr/bin/python3` 为 **Python 3.9.6**；独立 `.venv`，没有改全局 Python，也不需要 OpenAI SDK。
- 主依赖实际安装：FastAPI **0.115.6**、Pydantic **2.10.4**、Uvicorn **0.34.0**、HTTPX **0.28.1**；Starlette **0.41.3**、AnyIO **4.7.0**。
- 这是为已有 Python 3.9 固定的教学快照，**不是最新版声明或生产依赖安全背书**。完整锁定依赖已保存为 `requirements.txt`，上线前应单独升级运行时并验证。
- 源码、测试、HTTP 验证、日志与来源都在：`00_进度/验证/2026-12-08/`（相对于学习根目录）。

已落盘的完整依赖清单：
```text
annotated-types==0.7.0
anyio==4.7.0
certifi==2026.11.20
click==8.1.8
exceptiongroup==1.3.2
fastapi==0.115.6
h11==0.16.0
httpcore==1.0.9
httpx==0.28.1
idna==3.20
pydantic==2.10.4
pydantic_core==2.27.2
sniffio==1.3.1
starlette==0.41.3
typing_extensions==4.16.0
uvicorn==0.34.0
```

本机直接复跑（不用重新安装）：
```bash
cd '/Users/alion/DemoProjects/ToDoList/AI每日学习/00_进度/验证/2026-12-08'
.venv/bin/python test_app.py
.venv/bin/python verify_http.py
# 手动起服，保持此终端运行；结束按 Ctrl+C
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8768
```
另一终端发演示请求：
```bash
curl -sS 'http://127.0.0.1:8768/health'
curl -sS 'http://127.0.0.1:8768/v1/triage' \
  -H 'Content-Type: application/json' \
  -d '{"ticket_id":"demo-001","text":"无法登录演示账号","max_actions":2}'
# 浏览器访问 http://127.0.0.1:8768/docs，查看交互式接口文档。
```
换机器复现：把证据目录中的 `app.py`、`test_app.py`、`verify_http.py` 与 `requirements.txt` 放在同一目录，用 Python 3.9 创建新环境后安装（不要复制旧 `.venv`）：
```bash
/usr/bin/python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python test_app.py
```

### 最小可运行代码（完整 `app.py`）
```python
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
```

### 实跑结果与边界
代码先在 `/tmp` 运行，通过后源码保留到证据目录。**13 项 TestClient 测试通过**：健康检查、成功 DTO、数字字符串/布尔/额外字段/空白/缺字段/越界/非法编号、依赖替换、响应契约 500、超时 504、OpenAPI；另启动真实 Uvicorn 做 loopback HTTP 请求。真实输出节选如下（完整输出见 `test-output.txt`、`http-output.txt`）：
```text
----------------------------------------------------------------------
Ran 13 tests in 0.582s

OK

GET /health 200 {"status": "ok", "provider": "deterministic-demo"}
POST /v1/triage 200 {"ticket_id": "demo-001", "category": "account", "summary": "无法登录演示账号", "actions": ["核查演示账号状态", "核查登录错误码"], "provider": "deterministic-demo"}
数字字符串 422 {"detail": [{"type": "int_type", "loc": ["body", "max_actions"], "msg": "Input should be a valid integer", "input": "2"}]}
额外字段 422 {"detail": [{"type": "extra_forbidden", "loc": ["body", "debug"], "msg": "Extra inputs are not permitted", "input": true}]}
GET /openapi.json 200 请求/响应模型可读取
GET /docs 200
5个并发请求 [200, 200, 200, 200, 200] 实测耗时=0.065s（演示I/O，不是模型性能）
HTTP验证 PASS
Uvicorn子进程已回收，退出码 -15
```
- 5 个并发请求均返回 200，耗时只针对 50 ms 模拟等待，**不能当真实模型的吞吐/延迟结论**。Uvicorn 被验证脚本主动终止，`-15` 是回收子进程的 SIGTERM，不是验证失败。
- `NOT_EXECUTED`：真实 LLM、数据库、Android/Web 客户端及部署环境；本课未接入这些对象。依赖安装、TestClient 和真实 HTTP 验证均已执行，不拿标准库服务冒充 FastAPI。

### 踩坑提示
1. **生命周期测试必须真正启动。** `with TestClient(app)` 或本测试的 `__enter__/__exit__` 才会运行 lifespan；忽略它会导致 `app.state.analyzer` 不存在。覆盖依赖后要清理，避免下一用例“借用了上一用例的服务”。
2. **错误路径要区分客户端与服务端。** TestClient 默认会把服务异常抛到测试进程；要断言对外 500，本测试使用 `raise_server_exceptions=False`，并单独保留非法输出夹具。
3. **超时不是远端终止承诺。** `wait_for` 会取消等待的协程，但不能保证未来真实远端已停止、已退款；今天只验证本地演示协程。绑定 `127.0.0.1`，不要把无鉴权 POC 直接暴露公网。

## 3 动手 / 跨端联想（20 min）

### 动手任务：加一个“只改契约、不接模型”的可验证增量
为 `TriageRequest` 新增 `include_summary: bool = True`；当它为 `false` 时输出 `summary=null`，而不是空字符串。同步把 `TriageResponse.summary` 改为 `Optional[str]`，为非空字符串保留长度约束（Python 3.9 使用 `typing.Optional`）。

建议分配：5 分钟改输入/输出 DTO，8 分钟改路由并增加 2 项测试，5 分钟运行，2 分钟复述。
- 断言 1：`include_summary=false` 得到 `200` 和 `summary=null`；默认行为与旧测试相同。
- 断言 2：`include_summary="false"` 得到 `422`，别让字符串偷偷转成布尔值。
- 验收：原 13 项仍通过、新 2 项通过、OpenAPI 能体现 summary 可为 null。**这项增量留给你，不预先代做。**

### 与我的背景结合
- **Android / Kotlin**：`TriageRequest` / `TriageResponse` 就是 Retrofit DTO 的后端契约。端上可先分 `成功数据 / 422 字段输入错误 / 504 等待超时 / 500 服务缺陷`；今天不修改 Android 工程。
- **Vue / React**：把 `detail[].loc` 映射到表单字段，例如 `max_actions`；不要把 schema 的 `integer` 误以为浏览器输入框天然发数字，提交前明确 `Number(...)`，服务端仍负责最终校验。
- **FDE 交付**：交一份“启动命令 + OpenAPI + 成功/失败请求样例 + 可替换分析器”，比只交截图更有接续价值。真实 SDK 接入前先让客户确认字段与错误责任，避免模型更换逼着所有端重写。

## 4 动态与机会（20 min）

> 以下 1 条新动向、1 条岗位、1 条工具资料均已阅读正文；来源访问日 **2026-12-08**，全部引用已用 `curl -sL` 得到 HTTP 200。发布日期、更新日未明确的页面不推测；证据见 `sources.json`。这不是“所有内容今天发布”。

- 🔥 **新动向（1 条）：Hugging Face《Harness Adapters for All, Now!》**——**2026-12-07 发布**，页面未单列更新日。正文介绍为既有 Harness 训练小型适配权重，也指出上下文压缩、工具回合对齐等基础设施错误可能伪装成模型错误。**影响判断**：你以后评估 Agent 服务，不能只换模型比得分，要固定工具协议、Harness 和完成条件；今天先把请求/响应契约做稳，M3 再补轨迹归因，不提前开训练专题。[来源](https://huggingface.co/blog/harness-adapters-for-all)
- 💼 **岗位观察（1 条）：Anthropic · Staff Forward Deployed Engineer（纽约 / 旧金山 / 西雅图）**——职位页未标明发布日期或更新日；不是昨天的伦敦岗位。正文要求 Python、生产系统建设与运维、端到端客户交付及架构判断，且明确 Agent 原型/副项目也可体现实践。**怎么补**：把现有 Android/前端优势接到可运行 Python 后端，逐步补模型接入、评测和容器交付；这是能力标尺，不能把“原型可计入经验”误读成 Staff 门槛低。[来源](https://job-boards.greenhouse.io/anthropic/jobs/5449229008)
- 🧰 **其他有价值信息（1 条）：Pydantic v2.10 Strict mode 官方资料**——版本化旧文档，未标明发布日期或更新日，**不是今日发布**。正文说明默认转型与 strict 的区别，严格模式对 Python 对象和 JSON 输入还可能有不同的允许规则。值得读：把 `strict=True` 当成可验证的业务边界，而不是“一键严格安全”。先阅读配置模型与字段的两种方式，再对照今天真实 422。[来源](https://docs.pydantic.dev/2.10/concepts/strict_mode/)

20 分钟读法：动态 7 分钟（找一个 Harness 失败模式）、岗位 5 分钟（圈出目前最大能力缺口）、Pydantic 8 分钟（对照 strict 与默认转型）。

## 5 明日预告与待复习（10 min）
- 明日主题：**轨道 3 · M2-02：SSE 流式输出接口与客户端（Android / 前端）端到端联调契约**。从今天稳定的一次性 JSON 接口迈向事件流，不再续讲单一 DTO 微专题。
- 待复习：① `await` 只让出可异步等待，不自动解决阻塞/CPU 工作；② 请求校验失败 422、输出契约缺陷 500、依赖超时 504 的责任边界；③ 依赖注入 + lifespan 让业务适配器可替换且有生命周期。
- 一句话复盘（自己填写）：

