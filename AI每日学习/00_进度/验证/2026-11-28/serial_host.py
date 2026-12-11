"""仅Host夹具：同一服务实例共享锁；非排队，非真实授权或远端取消。"""
from threading import Lock
from intent_host import Current, Decision, QueryService

class SerialQueryService:
    def __init__(self, path, current, query, receipt=None):
        self._lock = Lock()  # 每个资源域必须长期复用同一个实例。
        self._current = current  # 仅服务层的不可变合成状态，不接受UI批准票据。
        self._service = QueryService(path, lambda: self._current, query, receipt)

    def snapshot(self):
        if not self._lock.acquire(blocking=False):
            return None  # 忙时不返回可能误用的半途状态；不是无待确认操作。
        try:
            return self._current
        finally:
            self._lock.release()

    def set_current(self, state):
        # 仅已批准服务层调用。失败表示未应用，不能显示“撤权成功”。
        if not isinstance(state, Current):
            return Decision(False, '服务状态类型错误')
        if not self._lock.acquire(blocking=False):
            return Decision(False, '门禁忙，状态更新未应用')
        try:
            self._current = state  # 本地更新生效点：与查询放行使用同一把锁。
            return Decision(True, '本地状态更新已应用')
        finally:
            self._lock.release()

    def handle(self, intent):
        if not self._lock.acquire(blocking=False):
            return Decision(False, '门禁忙，本意图未执行')
        try:
            # 全程持锁仅适合有界本地stub；网络/慢IO不可照搬。
            # 旧handle在当前线程新建并关闭SQLite连接，不跨线程共享连接。
            return self._service.handle(intent)
        finally:
            self._lock.release()  # 仅查询本地临界区结束，不释放旧UNKNOWN。

if __name__ == '__main__':
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from threading import Thread, Event
    from ledger_host import Ledger, bootstrap_fixture
    from budget_host import seed_budget_fixture
    from intent_host import QueryOnceIntent
    with TemporaryDirectory() as d:
        p = Path(d)/'fixture.db'; bootstrap_fixture(p)
        i = ('op-1','account-A','sha256:fixture','backend-A:generation-1')
        l = Ledger(p); assert l.reserve(i); seed_budget_fixture(l,i,2); l.close()
        entered, release = Event(), Event()
        class Stub:
            def query(self, identity):
                entered.set()
                if not release.wait(2):
                    raise TimeoutError('本地有界夹具等待超时')
                return {'http':404}
        svc = SerialQueryService(p,Current(i,i),Stub()); result = []
        e = lambda n: QueryOnceIntent(*i,event_id=n)
        t = Thread(target=lambda: result.append(svc.handle(e('A'))),daemon=True)
        t.start()
        try:
            assert entered.wait(2), 'worker未进入query'
            print('并发B:',svc.handle(e('B')))
            print('在途撤权:',svc.set_current(Current(i,('revoked',*i[1:]))))
        finally:
            release.set(); t.join(3)
        assert not t.is_alive(), 'worker未退出'
        print('线程A:',result[0])
        print('结束后撤权:',svc.set_current(Current(i,('revoked',*i[1:]))))
        print('再次查询:',svc.handle(e('C')))
        l=Ledger(p); print('账本:',l.c.execute('SELECT state,slot FROM ops').fetchone());l.close()
        print('usage=NOT_EXECUTED（无模型调用；只测Host线程和本地查询桩）')
