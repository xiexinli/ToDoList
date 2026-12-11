"""真正启动子进程走stdio；超时5秒，父进程验证每个响应及失败边界。"""
import json
import subprocess
import sys
from pathlib import Path
from protocol_fixture import PREFIX, VERSION
META = {PREFIX+'protocolVersion': VERSION, PREFIX+'clientCapabilities': {},
        PREFIX+'clientInfo': {'name': 'lesson-client', 'version': '0.1.0'}}

def request(rid, method, **params):
    return {'jsonrpc': '2.0', 'id': rid, 'method': method,
            'params': {'_meta': dict(META), **params}}

messages = [request(1, 'server/discover'), request(2, 'tools/list'),
            request(3, 'tools/call', name='count_words', arguments={'text': 'Python runs MCP'}),
            request(4, 'resources/list'), request(5, 'resources/read', uri='demo://guide'),
            request(6, 'prompts/list'), request(7, 'prompts/get', name='explain', arguments={'topic': 'MCP'}),
            request(8, 'tools/call', name='count_words', arguments={'text': 7}),
            request(9, 'tools/call', name='count_words', arguments={'text': 'x'*81}),
            request(10, 'not/a/method'), request(11, 'server/discover'),
            {'jsonrpc': '2.0', 'id': 12, 'method': 'tools/list', 'params': {}},
            request(13, 'tools/call', name='count_words', arguments={'text': 'one'})]
messages[10]['params']['_meta'][PREFIX+'protocolVersion'] = '1900-01-01'
# 通知无id、不期待response；夹具不声称实现这项业务通知。
notification = {'jsonrpc': '2.0', 'method': 'notifications/lesson', 'params': {}}
payload = '\n'.join(json.dumps(x, ensure_ascii=False) for x in [notification]+messages)+'\n{bad-json}\n'
p = subprocess.run([sys.executable, str(Path(__file__).with_name('protocol_fixture.py'))],
                   input=payload, text=True, capture_output=True, timeout=5, encoding='utf-8')
assert p.returncode == 0, p.stderr
responses = [json.loads(line) for line in p.stdout.splitlines()]
assert len(responses) == len(messages)+1  # 13个request+1个解析错误；通知无响应。
by_id = {x['id']: x for x in responses}
assert set(by_id) == set(range(1,14)) | {None}
assert all(x['jsonrpc']=='2.0' and ('result' in x) != ('error' in x) for x in responses)
assert by_id[1]['result']['supportedVersions'] == [VERSION]
assert set(by_id[1]['result']['capabilities']) == {'tools','resources','prompts'}
assert by_id[2]['result']['tools'][0]['name'] == 'count_words'
assert by_id[3]['result']['structuredContent'] == {'words':3}
assert by_id[4]['result']['resources'][0]['uri'] == 'demo://guide'
assert '不是指令' in by_id[5]['result']['contents'][0]['text']
assert by_id[6]['result']['prompts'][0]['name'] == 'explain'
assert by_id[7]['result']['messages'][0]['content']['text'].endswith('MCP')
assert by_id[8]['error']['code'] == -32602
assert by_id[9]['result']['isError'] is True and 'error' not in by_id[9]
assert by_id[10]['error']['code'] == -32601
assert by_id[11]['error']['code'] == -32022
assert by_id[12]['error']['code'] == -32602
assert by_id[13]['result']['structuredContent'] == {'words':1}
assert by_id[None]['error']['code'] == -32700
# 新子进程无需initialize：modern每请求带meta，直接工具调用可成功。
direct = subprocess.run([sys.executable, str(Path(__file__).with_name('protocol_fixture.py'))],
                        input=json.dumps(messages[-1])+'\n', text=True, capture_output=True, timeout=5)
assert direct.returncode == 0
assert json.loads(direct.stdout)['result']['structuredContent'] == {'words':1}
Path(__file__).with_name('wire.json').write_text(json.dumps(responses,ensure_ascii=False,indent=2))
print('EXECUTED_STDIO: child_exit=0; request_cases=13; notification_responses=0; parse_error=-32700')
print('protocolVersion='+VERSION+'; primitives=tools/resources/prompts; words=3')
print('invalid_arguments=-32602; tool_business_error=isError:true; unsupported_version=-32022')
print('fresh_process_direct_call=PASS; stdout_all_json=PASS; logs_only_stderr=PASS')
print('model_usage=N/A (no model call); official_SDK/HTTP/OAuth/conformance=NOT_EXECUTED')
