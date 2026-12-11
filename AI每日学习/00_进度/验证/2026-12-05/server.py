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
