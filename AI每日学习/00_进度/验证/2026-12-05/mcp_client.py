"""连接昨日历史协议子集；不是官方SDK。只允许显式配置的本地Server。"""
import json
import selectors
import subprocess
import sys
from pathlib import Path

class Failure(RuntimeError):
    pass

class Client:
    def __init__(self, root):
        self.seq, self.trace = 0, []
        self.p = subprocess.Popen([sys.executable, str(Path(__file__).with_name('server.py')), str(root)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, encoding='utf-8')
        self.selector = selectors.DefaultSelector()
        self.selector.register(self.p.stdout, selectors.EVENT_READ)

    def rpc(self, method, **params):
        self.seq += 1
        msg = {'jsonrpc': '2.0', 'id': self.seq, 'method': method, 'params': params}
        self.p.stdin.write(json.dumps(msg, ensure_ascii=False)+'\n');self.p.stdin.flush()
        if not self.selector.select(3):
            raise Failure('stdio响应超时')
        answer = json.loads(self.p.stdout.readline())
        self.trace.append({'request':msg, 'response':answer})
        if answer.get('jsonrpc') != '2.0' or answer.get('id') != self.seq:
            raise Failure('协议响应关联错误')
        if 'error' in answer:
            raise Failure('RPC: '+str(answer['error']))
        result = answer.get('result')
        if not isinstance(result, dict):
            raise Failure('缺少对象结果')
        if result.get('isError') is True:
            raise Failure('TOOL: '+str(result.get('structuredContent')))
        return result

    def initialize(self):
        result = self.rpc('initialize', protocolVersion='2025-11-25', capabilities={},
                          clientInfo={'name':'note-brief-host','version':'0.1.0'})
        if result.get('protocolVersion') != '2025-11-25':
            raise Failure('本实验只支持2025-11-25')
        self.p.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n');self.p.stdin.flush()

    def close(self):
        self.p.stdin.close()
        try:
            self.p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.p.kill();self.p.wait(timeout=3)
        self.selector.close()
        self.p.stdout.close();self.p.stderr.close()
        return self.p.returncode
