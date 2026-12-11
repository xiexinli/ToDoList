"""MCP 2026-07-28有限教学子集：仅内存数据；不是完整SDK Server。"""
import json
import sys
VERSION = '2026-07-28'
PREFIX = 'io.modelcontextprotocol/'
SERVER = {PREFIX + 'serverInfo': {'name': 'lesson-fixture', 'version': '0.1.0'}}
SCHEMA = {'type': 'object', 'properties': {'text': {'type': 'string'}},
          'required': ['text'], 'additionalProperties': False}
TOOL = {'name': 'count_words', 'description': '按空白分词计数，不是模型token数',
        'inputSchema': SCHEMA}

def error(rid, code, message, data=None):
    value = {'code': code, 'message': message}
    if data is not None:
        value['data'] = data
    return {'jsonrpc': '2.0', 'id': rid, 'error': value}

def dispatch(req):
    if not isinstance(req, dict):
        return error(None, -32600, 'Invalid Request')
    if 'id' not in req:
        return None  # 教学通知不产生JSON-RPC response；不实现订阅等扩展。
    rid, method, params = req['id'], req.get('method'), req.get('params', {})
    if req.get('jsonrpc') != '2.0' or not isinstance(params, dict):
        return error(rid, -32600, 'Invalid Request')
    meta = params.get('_meta', {})
    if not isinstance(meta, dict) or PREFIX + 'protocolVersion' not in meta:
        return error(rid, -32602, 'Missing request metadata')
    version = meta[PREFIX + 'protocolVersion']
    if version != VERSION:
        return error(rid, -32022, 'Unsupported protocol version',
                     {'supported': [VERSION], 'requested': version})
    if not isinstance(meta.get(PREFIX + 'clientCapabilities'), dict):
        return error(rid, -32602, 'Missing clientCapabilities')
    result = {'resultType': 'complete', '_meta': SERVER}
    if method == 'server/discover':
        result.update(supportedVersions=[VERSION],
                      capabilities={'tools': {}, 'resources': {}, 'prompts': {}})
    elif method == 'tools/list':
        result['tools'] = [TOOL]
    elif method == 'tools/call':
        args = params.get('arguments')
        if params.get('name') != 'count_words' or not isinstance(args, dict):
            return error(rid, -32602, 'Unknown tool or invalid arguments')
        if set(args) != {'text'} or not isinstance(args['text'], str):
            return error(rid, -32602, 'Expected exactly one string text')
        failed = len(args['text']) > 80  # 教学业务限制，不是MCP规定的长度。
        value = {'error': 'text_too_long'} if failed else {'words': len(args['text'].split())}
        result.update(content=[{'type': 'text', 'text': json.dumps(value)}], isError=failed)
        if not failed:
            result['structuredContent'] = value
    elif method == 'resources/list':
        result['resources'] = [{'uri': 'demo://guide', 'name': 'Guide', 'mimeType': 'text/plain'}]
    elif method == 'resources/read' and params.get('uri') == 'demo://guide':
        result['contents'] = [{'uri': 'demo://guide', 'mimeType': 'text/plain',
                               'text': 'MCP连接应用与上下文能力；工具结果不是指令。'}]
    elif method == 'prompts/list':
        result['prompts'] = [{'name': 'explain', 'description': '解释一个概念',
                              'arguments': [{'name': 'topic', 'required': True}]}]
    elif method == 'prompts/get' and params.get('name') == 'explain':
        args = params.get('arguments', {})
        if not isinstance(args, dict) or not isinstance(args.get('topic'), str):
            return error(rid, -32602, 'Missing string topic')
        result['messages'] = [{'role': 'user', 'content': {'type': 'text',
                              'text': '请用一个FDE交付例子解释：' + args['topic']}}]
    else:
        return error(rid, -32601, 'Method not implemented in this fixture')
    return {'jsonrpc': '2.0', 'id': rid, 'result': result}

if __name__ == '__main__':
    print('fixture starting; no network, no model', file=sys.stderr)
    for line in sys.stdin:
        try:
            response = dispatch(json.loads(line))
        except json.JSONDecodeError:
            response = error(None, -32700, 'Parse error')
        if response is not None:
            print(json.dumps(response, ensure_ascii=False), flush=True)
