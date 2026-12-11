"""Host短锁夹具：共享实例；不联网；本地flight结束不是远端释放。"""
from dataclasses import dataclass, replace
from threading import Lock
import sqlite3
from intent_host import Current, Decision, QueryOnceIntent
from ledger_host import Ledger, valid
from budget_host import PersistentBudget
from query_host import FixtureAdapter

@dataclass(frozen=True)
class Flight:
    token: int
    identity: tuple
    version: int
    adapter: object

class ShortQueryService:
    def __init__(self, path, current, query, receipt=None):
        self.path, self._current, self.query = path, current, query
        self.receipt, self._lock = receipt, Lock()
        self._flight, self._seq, self._seen = None, 0, set()

    def set_current(self, state):
        if not isinstance(state, Current):
            return Decision(False, '状态类型错误')
        if not self._lock.acquire(timeout=0.5):
            return Decision(False, '短锁忙，更新未应用')
        try:
            # 即使撤权再恢复同身份，也不能复活旧版本回包。
            self._current = replace(state, version=self._current.version + 1)
            return Decision(True, '本地状态更新已应用（非远端取消）')
        finally:
            self._lock.release()

    def handle(self, intent):
        deny = lambda s: Decision(False, s)
        if not self._lock.acquire(timeout=0.5):
            return deny('短锁忙，本意图未执行')
        try:
            s = self._current
            if not isinstance(intent, QueryOnceIntent) or not valid(intent.identity):
                return deny('意图身份不完整')
            if not isinstance(intent.event_id, str) or not intent.event_id:
                return deny('缺少事件ID')
            key = (intent.identity, intent.event_id)
            if key in self._seen or self._flight is not None or s.inflight is not False:
                return deny('事件已消费或查询在途')
            if (s.store_ok is not True or s.contract is not True or
                    not valid(s.identity) or s.identity != intent.identity or
                    not valid(s.scope) or s.scope != intent.identity):
                return deny('当前存储/身份/契约/scope不允许')
            if type(s.version) is not int or s.version < 0 or (
                    intent.expected_version is not None and (
                    type(intent.expected_version) is not int or intent.expected_version != s.version)):
                return deny('版本无效或过期')
            self._seen.add(key)  # 保守消费；提交失败不自动重投事件。
            b = PersistentBudget(self.path, intent.identity)  # 当前线程连接。
            try:
                if not b.take():  # 内部重查完整占位，扣减COMMIT成功才返回True。
                    return deny('预算未提交：' + b.reason)
            finally:
                b.close()
            self._seq += 1
            f = Flight(self._seq, intent.identity, s.version,
                       FixtureAdapter(contract=s.contract, scope=s.scope, receipt=self.receipt))
            self._flight = f  # COMMIT与发布flight之间不放锁。
        finally:
            self._lock.release()
        try:
            reply = self.query.query(f.identity)  # 锁外有界本地查询；不是生成。
        except Exception:
            reply = None  # 失败不退款、不清UNKNOWN。
        return self._complete(f, reply)

    def _complete(self, f, reply):
        if not self._lock.acquire(timeout=0.5):
            return Decision(True, '待确认：回写锁忙，保留flight')
        try:
            if self._flight is not f:
                return Decision(True, '待确认：旧flight回包，不触碰新占位')
            try:
                s = self._current
                if (s.version != f.version or s.identity != f.identity or
                        s.scope != f.identity or s.store_ok is not True or s.contract is not True or
                        s.inflight is not False):
                    return Decision(True, '待确认：版本/身份/授权已变化')
                if not f.adapter.verify(reply, f.identity):
                    return Decision(True, '待确认：状态或证据不充分')
                l = Ledger(self.path)  # 当前回写线程的新连接，不跨线程复用。
                try:
                    ok = l.finish(f.identity, trusted=True, terminal=True, released=True)
                    return Decision(True, '已对账：终结并释放' if ok else '待确认：账本提交未成功')
                finally:
                    l.close()
            finally:
                self._flight = None  # 只移除相同票据；绝不删除UNKNOWN或退款。
        except sqlite3.Error:
            return Decision(True, '待确认：持久回写失败')
        finally:
            self._lock.release()
