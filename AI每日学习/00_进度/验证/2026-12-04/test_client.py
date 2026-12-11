"""真实 stdio 子进程端到端测试；仅创建隔离夹具。"""
import json
import selectors
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
log = []
with tempfile.TemporaryDirectory(prefix='mcp-notes-fixture-') as tmp:
    root = Path(tmp) / 'notes'
    root.mkdir()
    (root / 'android.md').write_text('# Android 联调\nSSE 展示增量内容。\nUI 应显示工具错误。\n', encoding='utf-8')
    (root / 'agent.md').write_text('# Agent 交付\nMCP 连接受控工具。\n先查询，再读引用。\n边界必须可复现。\n', encoding='utf-8')
    outside = Path(tmp) / 'outside.md'
    outside.write_text('FIXTURE_SECRET_NEVER_RETURN', encoding='utf-8')
    (root / 'escape.md').symlink_to(outside)
    proc = subprocess.Popen([sys.executable, str(HERE / 'server.py'), str(root)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding='utf-8')
    selector = selectors.DefaultSelector()
    selector.register(proc.stdout, selectors.EVENT_READ)
    seq = 0
    def rpc(method, params=None, raw=None):
        global seq
        seq += 1
        msg = {'jsonrpc': '2.0', 'id': seq, 'method': method, 'params': params or {}}
        wire = raw if raw is not None else json.dumps(msg, ensure_ascii=False)
        proc.stdin.write(wire + '\n'); proc.stdin.flush()
        assert selector.select(3), '响应超时'
        answer = json.loads(proc.stdout.readline())
        if raw is None:
            assert answer['id'] == seq
        log.append({'request': wire, 'response': answer})
        return answer
    count = 0
    def ok(label, condition):
        global count
        assert condition, label
        count += 1
        print('PASS ' + label)
    try:
        proc.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n'); proc.stdin.flush()
        ok('初始化前拒绝工具调用', rpc('tools/list')['error']['code'] == -32000)
        init = rpc('initialize', {'protocolVersion': '2025-11-25', 'capabilities': {},
                                  'clientInfo': {'name': 'test', 'version': '0.1.0'}})['result']
        ok('实际选择版本 2025-11-25', init['protocolVersion'] == '2025-11-25')
        proc.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n'); proc.stdin.flush()
        ok('发现两个工具及参数Schema', len(rpc('tools/list')['result']['tools']) == 2)
        resources = rpc('resources/list')['result']['resources']
        ok('资源只含两份白名单笔记且排除符号链接', {x['name'] for x in resources} == {'agent.md', 'android.md'})
        found = rpc('tools/call', {'name': 'search_notes', 'arguments': {'query': 'MCP', 'limit': 1}})['result']
        ok('关键词检索返回引用URI', found['structuredContent']['matches'][0]['uri'] == 'note:///agent.md')
        print('SEARCH ' + json.dumps(found['structuredContent'], ensure_ascii=False))
        summary = rpc('tools/call', {'name': 'summarize_note', 'arguments': {'uri': 'note:///agent.md'}})['result']
        ok('抽取摘要与兼容文本内容一致', json.loads(summary['content'][0]['text']) == summary['structuredContent'])
        print('SUMMARY ' + json.dumps(summary['structuredContent'], ensure_ascii=False))
        ok('读取资源原文', 'SSE' in rpc('resources/read', {'uri': 'note:///android.md'})['result']['contents'][0]['text'])
        for label, args in [('空query', {'query': ''}), ('额外参数', {'query': 'MCP', 'path': '../outside.md'}),
                             ('布尔limit', {'query': 'MCP', 'limit': True}), ('超界limit', {'query': 'MCP', 'limit': 6}),
                             ('缺失query', {}), ('错误类型query', {'query': 123})]:
            answer = rpc('tools/call', {'name': 'search_notes', 'arguments': args})['result']
            ok(label + ' 返回 INPUT_VALIDATION/isError', answer['isError'] and answer['structuredContent']['code'] == 'INPUT_VALIDATION')
        ok('arguments非对象是协议错误 -32602', rpc('tools/call', {'name': 'search_notes', 'arguments': []})['error']['code'] == -32602)
        ok('未知工具返回 -32602', rpc('tools/call', {'name': 'unknown'})['error']['code'] == -32602)
        for uri in ['note:///../outside.md', 'note:///%2e%2e/outside.md', 'file://' + str(outside), 'note:///escape.md', 'note:///missing.md']:
            result = rpc('tools/call', {'name': 'summarize_note', 'arguments': {'uri': uri}})['result']
            ok('拒绝越界或缺失 ' + uri.split('/')[-1], result['isError'] is True and result['structuredContent']['code'] == 'NOTE_UNAVAILABLE')
        ok('资源越界是协议错误 -32002', rpc('resources/read', {'uri': 'note:///../outside.md'})['error']['code'] == -32002)
        ok('未知方法返回 -32601', rpc('not/a/method')['error']['code'] == -32601)
        ok('无效JSON返回 -32700', rpc('', raw='{broken')['error']['code'] == -32700)
        (root / 'large.md').write_text('x' * 65537, encoding='utf-8')
        ok('大文件业务错误不泄露内容', rpc('tools/call', {'name': 'summarize_note', 'arguments': {'uri': 'note:///large.md'}})['result']['isError'])
        ok('夹具秘密未出现在任何响应', 'FIXTURE_SECRET_NEVER_RETURN' not in json.dumps([r['response'] for r in log]))
    finally:
        proc.stdin.close()
        proc.wait(timeout=3)
        stderr = proc.stderr.read()
        selector.close()
        (HERE / 'protocol.ndjson').write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in log) + '\n', encoding='utf-8')
    ok('服务端退出0且stderr为空', proc.returncode == 0 and not stderr)
    print('RESULT %d checks passed; server_exit=%d; usage=不适用（未调用模型）' % (count, proc.returncode))
