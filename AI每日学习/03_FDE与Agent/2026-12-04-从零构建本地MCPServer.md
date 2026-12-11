# 2026-12-04（周五）· 从零构建本地 MCP Server：白名单笔记工具、资源与结构化错误

## 0 速览（30 秒读完）
- 今日主题：把受控 Markdown 目录变成能发现、能检索、能引用原文的本地 MCP 服务。
- 所属轨道与技能定位：轨道 3 · M1-02 协议与上下文底座 / 适应能力：跨系统工具连接与可交付的安全边界。
- 学完你能做到：用真实 stdio 客户端启动自己的 Server，验证两个工具、资源读取、参数校验与路径越界拒绝。
- 预计时长：2 小时（概念 25 / 代码 45 / 动手 20 / 动态 20 / 收尾 10）。

## 1 概念精讲（25 min）
- 一句话定义：MCP Server 是工具与数据的协议适配层；它把业务函数包装为可发现的工具，把可引用的数据包装为资源，**它不等于模型或 Agent**。
- 为什么现在必须懂：FDE 现场交付往往从“让助手查企业资料”开始。你的前端/Android 展示能力已有，欠缺的是把后端能力交成一个边界清楚、输入可验证、失败可解释的接口。今天不用模型，先把这段可靠连接交出来。

### 把“检索动作”与“引用材料”拆开
```text
真实客户端（test_client.py）
  └─启动子进程 server.py，仅连接隔离夹具目录
      ├─tools/list → 发现 search_notes / summarize_note 与 inputSchema
      ├─tools/call(search_notes) → 字面检索 → matches[uri, title, excerpt]
      ├─resources/list → 白名单 note:///agent.md、note:///android.md
      ├─resources/read(uri) → 原文，交给 Host 决定是否入上下文
      └─tools/call(summarize_note) → 标题 + 前三条正文（确定性抽取）
          全程：JSON-RPC 换行消息走 stdout，日志只能走 stderr
```
- **Tools** 表达“做什么”，`inputSchema` 告诉客户端参数形状；它不是权限系统，Server 仍须校验。
- **Resources** 表达“有哪些可引用材料”，URI 是标识符，不是任意本地路径。这里 `note:///agent.md` 只能精确匹配白名单，不接受客户端提供目录。
- **两层错误**：未知工具、`arguments` 非对象属于调用结构问题，返回 JSON-RPC `error`；已知工具的 Schema/业务校验失败，返回 `result.isError=true`，并给出 `structuredContent.code/message`。例如超界 `limit` 是工具输入校验失败，不应统统抛成协议故障。资源不存在则按资源协议返回 `-32002`。依据：[Tools（2025-11-25）](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)、[Resources（2025-11-25）](https://modelcontextprotocol.io/specification/2025-11-25/server/resources)。

### 今天明确练“历史兼容子集”，不冒充最新版
今天锁定协议 **2025-11-25**：`initialize → notifications/initialized → tools/resources`。测试实际读取并断言 Server 选择的 `protocolVersion`；这是自写 Server + 自写真实 stdio 客户端，不是官方 SDK 互操作测试。[历史生命周期](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)描述这套握手。

截至今日读取，[2026-07-28 版本规范](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning)是按请求 `_meta` 携带版本/身份/能力的现代机制，Server 须实现 `server/discover`；不要把今天的握手搬过去声称兼容。官方 Python SDK 当前 README 要求 **Python 3.11+**，本机实跑环境为 3.9.6，因此选择零依赖教学子集，不安装全局包、不改 DHwork MCP 配置；生产或真实 Host 接入改用匹配版本的官方 SDK。

- 常见误区：
  1. 很多人以为“能吐 JSON 就是合规 MCP”，其实还需要版本、能力、消息形状与互操作验收；今天只承诺测试覆盖的子集。
  2. 很多人以为“只读工具天然安全”，其实读取越界同样会泄露数据；URI 必须映射到受控文件，而不是字符串拼接路径。
  3. 很多人以为“结构化返回就是模型结构化生成”，其实今天只是 Server 返回 JSON 数据；摘要是抽取式，没有模型、Token 或生成费用。
- 📝 我的复述：

## 2 实战代码（45 min）
- 场景：FDE 给助手接入获准公开的项目笔记；先搜关键字、再拿 URI 读原文。只用 `/tmp` 内两份合成 Markdown，不遍历你的学习目录或任何客户资料。
- 环境与依赖：macOS，`/usr/bin/python3` **3.9.6**；仅标准库，无 pip、openai、网络服务、模型调用。
- 完整源码随笔记保存：[server.py](../00_进度/验证/2026-12-04/server.py)、[test_client.py](../00_进度/验证/2026-12-04/test_client.py)。客户端自动建夹具、启动 Server、发消息、核对响应 ID 和错误，然后销毁夹具。
- 最小可运行代码（完整服务端；手写校验只覆盖这两个 Schema）：
```python
"""Python 3.9 零依赖；只实现 MCP 2025-11-25 的教学子集。"""
import json
import sys
from pathlib import Path
from urllib.parse import quote

VERSION = '2025-11-25'
ROOT = Path(sys.argv[1]).resolve(strict=True)
MAX_BYTES = 65536
READY = False
INITIALIZED = False


class RpcError(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message


def notes():
    # 只列顶层 Markdown；拒绝符号链接，不读取用户真实资料。
    return {'note:///' + quote(p.name, safe=''): p
            for p in sorted(ROOT.glob('*.md'))
            if not p.is_symlink() and p.is_file() and p.resolve().parent == ROOT}


def read_note(uri):
    # URI 精确白名单，不把客户端 URI 拼成任意文件路径。
    p = notes().get(uri)
    if p is None:
        raise RpcError(-32002, '笔记不存在或不在白名单')
    with p.open('rb') as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise RpcError(-32000, '笔记超过 64 KiB 限制')
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        raise RpcError(-32000, '笔记不是 UTF-8')


TOOLS = [
    {'name': 'search_notes', 'description': '在白名单 Markdown 中按字面关键词检索',
     'inputSchema': {'type': 'object', 'properties': {
         'query': {'type': 'string', 'minLength': 1, 'maxLength': 80},
         'limit': {'type': 'integer', 'minimum': 1, 'maximum': 5, 'default': 3}},
         'required': ['query'], 'additionalProperties': False}},
    {'name': 'summarize_note', 'description': '抽取标题与前三条非空正文；不是模型摘要',
     'inputSchema': {'type': 'object', 'properties': {
         'uri': {'type': 'string', 'minLength': 1}},
         'required': ['uri'], 'additionalProperties': False}}
]


def validate(name, args):
    # 手写校验仅覆盖上面两个 Schema，绝不是通用 JSON Schema 引擎。
    if not isinstance(args, dict):
        raise RpcError(-32602, 'arguments 必须是对象')
    schema = next(t['inputSchema'] for t in TOOLS if t['name'] == name)
    if set(args) - set(schema['properties']) or set(schema['required']) - set(args):
        raise RpcError(-32602, '参数缺失或包含额外字段')
    key = 'query' if name == 'search_notes' else 'uri'
    if not isinstance(args[key], str) or not args[key].strip():
        raise RpcError(-32602, key + ' 必须是非空字符串')
    if name == 'search_notes':
        limit = args.get('limit', 3)
        if len(args['query']) > 80 or type(limit) is not int or not 1 <= limit <= 5:
            raise RpcError(-32602, 'query 最长 80 字；limit 必须是 1~5 的整数')


def tool_result(data, failed=False):
    return {'content': [{'type': 'text', 'text': json.dumps(data, ensure_ascii=False)}],
            'structuredContent': data, 'isError': failed}


def call_tool(params):
    name = params.get('name')
    if name not in {t['name'] for t in TOOLS}:
        raise RpcError(-32602, '未知工具')
    args = params.get('arguments', {})
    if not isinstance(args, dict):
        raise RpcError(-32602, 'arguments 必须是对象')
    try:
        validate(name, args)
        if name == 'search_notes':
            found = []
            for uri, p in notes().items():
                text = read_note(uri)
                lines = [s.strip() for s in text.splitlines() if args['query'].casefold() in s.casefold()]
                if lines:
                    found.append({'uri': uri, 'title': p.stem, 'excerpt': lines[0][:160]})
                if len(found) >= args.get('limit', 3):
                    break
            return tool_result({'matches': found})
        text = read_note(args['uri'])
        lines = [s.strip() for s in text.splitlines() if s.strip()]
        return tool_result({'uri': args['uri'], 'title': lines[0] if lines else '',
                            'summary': lines[1:4], 'method': 'extractive'})
    except RpcError as e:
        # 工具业务错误仍是 result，便于调用方理解并改正；不是协议 error。
        return tool_result({'code': 'INPUT_VALIDATION' if e.code == -32602 else 'NOTE_UNAVAILABLE',
                            'message': e.message}, True)


def dispatch(req):
    global READY, INITIALIZED
    if not isinstance(req, dict) or req.get('jsonrpc') != '2.0' or not isinstance(req.get('method'), str):
        raise RpcError(-32600, '无效 JSON-RPC 请求')
    params = req.get('params', {})
    if not isinstance(params, dict):
        raise RpcError(-32602, 'params 必须是对象')
    method = req['method']
    if method == 'initialize':
        if not isinstance(params.get('protocolVersion'), str):
            raise RpcError(-32602, '缺少 protocolVersion')
        INITIALIZED = True
        # 仅提供这个历史版本；客户端必须核对选择结果，不能假装是最新版。
        return {'protocolVersion': VERSION, 'capabilities': {'tools': {}, 'resources': {}},
                'serverInfo': {'name': 'fixture-notes', 'version': '0.1.0'}}
    if method == 'notifications/initialized':
        if not INITIALIZED:
            raise RpcError(-32000, '先发送 initialize')
        READY = True
        return None
    if method == 'ping':
        return {}
    if not READY:
        raise RpcError(-32000, '尚未完成历史版初始化')
    if method == 'tools/list':
        return {'tools': TOOLS}
    if method == 'tools/call':
        return call_tool(params)
    if method == 'resources/list':
        return {'resources': [{'uri': u, 'name': p.name, 'mimeType': 'text/markdown'}
                              for u, p in notes().items()]}
    if method == 'resources/read':
        uri = params.get('uri')
        if not isinstance(uri, str):
            raise RpcError(-32602, 'uri 必须是字符串')
        return {'contents': [{'uri': uri, 'mimeType': 'text/markdown', 'text': read_note(uri)}]}
    raise RpcError(-32601, '未知方法')


# stdio 一行一个 JSON；stdout 只能输出协议，诊断写 stderr。
for raw in sys.stdin.buffer:
    req, response = None, None
    try:
        if len(raw) > 1024 * 1024:
            raise RpcError(-32600, '请求超过教学限制')
        try:
            req = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            raise RpcError(-32700, 'JSON 解析失败')
        result = dispatch(req)
        if isinstance(req, dict) and 'id' in req:
            response = {'jsonrpc': '2.0', 'id': req['id'], 'result': result}
    except RpcError as e:
        # notification 不返回 error；格式错误（无法判断 notification）则返回 null id。
        if not isinstance(req, dict) or 'id' in req or 'method' not in req:
            response = {'jsonrpc': '2.0', 'id': req.get('id') if isinstance(req, dict) else None,
                        'error': {'code': e.code, 'message': e.message}}
    except Exception:
        print('服务端内部异常', file=sys.stderr, flush=True)
        if isinstance(req, dict) and 'id' in req:
            response = {'jsonrpc': '2.0', 'id': req['id'],
                        'error': {'code': -32603, 'message': '内部错误'}}
    if response is not None:
        print(json.dumps(response, ensure_ascii=False), flush=True)
```

### 运行命令与真实结果
复制两份保存的源码到一个新临时目录即可重跑，无需填写真实笔记路径：
```bash
E='/Users/alion/DemoProjects/ToDoList/AI每日学习/00_进度/验证/2026-12-04'
D=$(mktemp -d /tmp/mcp-notes-practice.XXXXXX)
cp "$E/server.py" "$E/test_client.py" "$D/"
/usr/bin/python3 "$D/test_client.py"
```
本轮先在 `/tmp` 实跑，然后将同一源码正式落盘；真实输出摘录：
```text
SEARCH {"matches": [{"uri": "note:///agent.md", "title": "agent", "excerpt": "MCP 连接受控工具。"}]}
SUMMARY {"uri": "note:///agent.md", "title": "# Agent 交付", "summary": ["MCP 连接受控工具。", "先查询，再读引用。", "边界必须可复现。"], "method": "extractive"}
RESULT 26 checks passed; server_exit=0; usage=不适用（未调用模型）
```
- 实跑结果与边界：客户端与服务端退出码均为 0；26 项检查覆盖发现/检索/资源读取、Schema 校验、越界 URI/编码越界/外链符号链接拒绝、64 KiB 文件限制与错误分层。**NOT_EXECUTED**：官方 SDK/真实 Host 互操作、现代 2026-07-28 协议、HTTP/OAuth、模型和真实业务资料；不是全协议符合性或生产安全认证。完整命令、stdout 与协议往返见 [验证目录](../00_进度/验证/2026-12-04/)。
- 踩坑提示：
  1. `bool` 在 Python 是 `int` 子类，`isinstance(True, int)` 为真；`limit` 用 `type(x) is int` 拒绝布尔值。
  2. 调试 `print()` 写到 stdout 会污染协议。客户端按响应 ID 核对，有 3 秒等待预算，不把“没响应”当成功。
  3. 精确白名单能挡本例路径穿越，但目录必须由可信方维护；检查后文件被恶意替换的 TOCTOU、请求读入前的硬内存限制、分页/取消/限流等尚未实现。需要交付时使用 SDK 与受限权限/沙箱，不让本例扫描大目录。

## 3 动手 / 跨端联想（20 min）
- 动手任务：给 `search_notes` 增加可选 `title_only: boolean`（默认 false），同步更新 Schema、手写校验与检索逻辑。只匹配首行标题，并在客户端加“标题命中 / 仅正文命中应被排除 / 字符串冒充布尔值”三项断言。目标：原 26 项仍过，新 3 项通过；不要改版本握手。
- 与我的背景结合：
  - Android/Compose：把 `matches` 映射为可点击引用列表；展示工具业务错误而非永远转圈。今天不在 Android 上启动 Python，也不续端云对账。
  - Vue/React：一个页面分“检索动作”和“原文引用”两区，先展示 URI 再允许显式加载全文，避免所有文件自动塞入上下文。
  - FDE：需求转译为“谁批准目录 → 哪些操作只读 → 输出长度上限 → 失败如何展示 → 怎么复跑”。这比先接模型更接近一份可验收 POC。

## 4 动态与机会（20 min）
> 下列来源于 2026-12-04 实读；全部执行 `curl -sL` 得到 HTTP 200。发布时间/更新日期与读取日期分开；不是声称今天刚发布，也不从搜索摘要推断事实。

- 🔥 新动向（1 条）：**MCP 两周年官方回顾：Skills over MCP 仍处 beta**（来源发布：2026-11-24）。官方正文同时回顾现代无状态核心，并说明 Skills 可把工具使用流程随 Server 提供。**影响判断**：你需要的不止“接口能调”，还要“知道如何编排接口”；今天完成工具与引用面，明天进入 Skill 工作流串联，不再连续第三天抠协议。— [官方博客](https://blog.modelcontextprotocol.io/posts/mcp-turns-two/)
- 💼 岗位观察（1 条）：**腾讯 CSIG · Agent 安全专家（深圳）**（官方岗位更新：2026-11-30）。职责明确包括运行时 Guardrails、MCP/工具供应链防护与自动化红队；要求 8 年以上安全/系统经验，以及 Go/Python/Rust/C++ 中至少两门语言。**怎么补**：这不是你的直接匹配岗位，但它揭示 Agent 交付里的安全要求；先把本例“未授权读取拒绝 + 可复跑负例”变成作品，再在轨道 4 补防注入/PII、轨道 3 M3 补评测与交付，不能把移动端年限等同安全年限。— [岗位页](https://careers.tencent.com/jobdesc.html?postId=2094685239933841408) · [已读职责与要求原文](https://careers.tencent.com/tencentcareer/api/post/ByPostId?postId=2094685239933841408)
- 🧰 其他有价值信息（1 条）：**官方 MCP Python SDK README**（页面未标注发布日期；读取：2026-12-04）。当前说明要求 Python 3.11+，示例入口为 `MCPServer`，并链接 v2 与迁移指南。**为什么值得看**：不要照抄旧 FastMCP 教程并臆造最新 API；未来真实 Host 接入时单建环境、锁包版本，今天不伪称已安装/验证 SDK。— [官方仓库](https://github.com/modelcontextprotocol/python-sdk) · [实读 README](https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/main/README.md)

## 5 明日预告与待复习（10 min）
- 明日主题：12-05 周六 · **M1-05 微实战：把本地笔记/工具库接成 MCP + Skill 小工作流**（轨道 3 应用串联，兼顾轨道 4 技能储备）。只组合本周“协议边界 + 今日笔记工具”，补一份最小 SKILL.md 导航；不新增第三天协议微专题。随后回到队列 M1-03：Skills 渐进式披露与 Context Engineering，再推进 Handoff → M2 Python 后端 → M3 Evals/可观测/Docker；Android 端侧模型仍后置。
- 待复习：① 检索动作与资源引用分开；② 调用结构错误与工具输入/业务错误分层；③ 历史握手与现代 per-request 元数据不要混用。
- 一句话复盘：
