"""Host教学：显式意图回到服务层；单进程顺序/重入夹具，零网络。"""
import sqlite3
from dataclasses import dataclass
from typing import Optional
from ledger_host import Ledger, valid
from budget_host import PersistentBudget, reconcile_persistent
from query_host import FixtureAdapter

@dataclass(frozen=True)
class QueryOnceIntent:
    op_id: str
    account: str
    digest: str
    backend: str
    event_id: str
    expected_version: Optional[int] = None

    @property
    def identity(self):
        return (self.op_id, self.account, self.digest, self.backend)

@dataclass(frozen=True)
class Current:
    # 只由服务层提供；不是从UI快照或远端JSON复制来的批准状态。
    identity: tuple
    scope: tuple
    version: int = 1
    store_ok: bool = True
    contract: bool = True
    inflight: bool = False

@dataclass(frozen=True)
class Decision:
    admitted: bool  # 仅本地门禁是否放行，不等于查询成功/后端已结束。
    reason: str

class QueryService:
    def __init__(self, path, read_current, query, receipt=None):
        self.path, self.read_current = path, read_current
        self.query, self.receipt = query, receipt
        self.busy, self.seen = False, set()  # 进程内；重启不保留事件去重。

    def handle(self, intent):
        deny = lambda reason: Decision(False, reason)
        if not isinstance(intent, QueryOnceIntent) or not valid(intent.identity):
            return deny('意图身份不完整')
        if not isinstance(intent.event_id, str) or not intent.event_id:
            return deny('缺少事件ID')
        key = (intent.identity, intent.event_id)
        if key in self.seen:
            return deny('事件已消费（仅进程内）')
        try:
            s = self.read_current()  # 点击执行时重读，不使用query_enabled授权。
        except Exception:
            return deny('当前状态不可读')
        if not isinstance(s, Current) or s.store_ok is not True:
            return deny('存储未就绪')
        if not valid(s.identity) or s.identity != intent.identity:
            return deny('当前身份已变化')
        if s.contract is not True or not valid(s.scope) or s.scope != intent.identity:
            return deny('当前契约或scope未批准')
        if s.inflight is not False or self.busy:
            return deny('查询仍在途')
        if type(s.version) is not int or s.version < 0:
            return deny('当前版本无效')
        if intent.expected_version is not None and (
                type(intent.expected_version) is not int or intent.expected_version != s.version):
            return deny('展示版本已过期')
        ledger, budget = Ledger(self.path), PersistentBudget(self.path, intent.identity)
        try:
            if ledger.c is None or budget.c is None:
                return deny('账本或预算不可读')
            row = ledger.c.execute(
                'SELECT op_id,account,digest,backend FROM ops WHERE slot=1').fetchone()
            if row != intent.identity:
                return deny('持久占位身份不匹配')
            r = budget.c.execute(
                'SELECT remaining FROM query_budget WHERE op_id=? AND account=? '
                'AND digest=? AND backend=?', intent.identity).fetchone()
            if r is None or type(r[0]) is not int or r[0] <= 0:
                return deny('当前预算不可用或耗尽')
            self.busy = True
            self.seen.add(key)  # 保守消费；失败不自动重投/退款。
            try:
                adapter = FixtureAdapter(contract=s.contract, scope=s.scope, receipt=self.receipt)
                # 复用旧take的事务重查与COMMIT，成功后旧query夹具才调用。
                return Decision(True, reconcile_persistent(ledger, adapter, self.query, budget))
            finally:
                self.busy = False
        except sqlite3.Error:
            return deny('持久门禁读取失败')
        finally:
            budget.close()
            ledger.close()

if __name__ == '__main__':
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from ledger_host import bootstrap_fixture
    from budget_host import seed_budget_fixture
    from query_host import QueryStub
    with TemporaryDirectory() as d:
        p = Path(d) / 'fixture.db'; bootstrap_fixture(p)
        i = ('op-1', 'account-A', 'sha256:fixture', 'backend-A:generation-1')
        l = Ledger(p); assert l.reserve(i); seed_budget_fixture(l, i, 2); l.close()
        current = [Current(i, i)]; q = QueryStub([{'http': 404}])
        svc = QueryService(p, lambda: current[0], q)
        e = QueryOnceIntent(*i, event_id='click-1', expected_version=1)
        print('显式点击:', svc.handle(e))
        print('同事件重投:', svc.handle(e))
        current[0] = Current(i, ('other-op', *i[1:]), version=2)
        print('旧按钮再点击:', svc.handle(QueryOnceIntent(*i, event_id='click-2')))
        print('fixture查询次数:', len(q.calls))
        print('usage=NOT_EXECUTED（无模型调用；真实业务查询/Android未执行）')
