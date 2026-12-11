"""只读Host适配器：同一服务锁；不查询、不扣额、不生成。"""
from dataclasses import dataclass, replace
from pathlib import Path
import sqlite3
from ledger_host import SCHEMA, valid
from budget_host import BSCHEMA
from query_host import FixtureAdapter
from ui_host import Snapshot, Phase, project

@dataclass(frozen=True)
class Frame:
    snapshot: Snapshot
    identity: tuple = ()
    version: int = -1
    flight_identity: tuple = ()
    flight_version: int = -1

def read_frame(svc, hidden=False):
    # 必须是handle/set_current/_complete共用的锁，不能新建UI锁。
    if not svc._lock.acquire(timeout=0.5):
        return Frame(Snapshot(phase=Phase.RESTORING, store_ok=False, hidden=hidden))
    c = None
    try:
        s, f = svc._current, svc._flight
        identity = s.identity if valid(s.identity) else ()
        fi = f.identity if f is not None else ()
        fv = f.version if f is not None else -1
        base = Snapshot(hidden=hidden, scope_approved=(s.contract is True and
                        valid(s.scope) and s.scope == identity),
                        identity_matches=bool(identity))
        def frame(snap):
            return Frame(snap, identity, s.version, fi, fv)
        if not identity or s.store_ok is not True:
            return frame(replace(base, store_ok=False))
        # 当前线程创建并关闭；ro防止读路径建库，BEGIN固定多表读取视图。
        c = sqlite3.connect(Path(svc.path).resolve().as_uri() + '?mode=ro',
                            uri=True, isolation_level=None, timeout=0.2)
        c.execute('BEGIN')
        if c.execute('PRAGMA quick_check').fetchone() != ('ok',):
            raise ValueError('存储校验失败')
        for name, schema in [('ops', SCHEMA), ('query_budget', BSCHEMA)]:
            if c.execute('SELECT sql FROM sqlite_master WHERE name=?',
                         (name,)).fetchone() != (schema,):
                raise ValueError('存储结构不兼容')
        active = c.execute('SELECT op_id,account,digest,backend FROM ops WHERE slot=1').fetchone()
        row = c.execute('SELECT op_id,account,digest,backend,state,slot FROM ops '
                        'WHERE op_id=?', (identity[0],)).fetchone()
        budget = c.execute('SELECT remaining FROM query_budget WHERE op_id=? AND '
                           'account=? AND digest=? AND backend=?', identity).fetchone()
        same = (row is None or tuple(row[:4]) == identity) and (
                active is None or tuple(active) == identity)
        remaining = budget[0] if budget and type(budget[0]) is int and budget[0] >= 0 else None
        base = replace(base, identity_matches=same, remaining=remaining)
        # flight非空优先，旧版本/撤scope/额度0仍在等待本地query返回。
        if f is not None or s.inflight is not False:
            return frame(replace(base, phase=Phase.QUERYING))
        if not same:
            return frame(base)
        if row is not None and row[4:] == ('UNKNOWN', 1):
            return frame(base)  # flight空不代表旧生成终结。
        if row is not None and row[4:] == ('TERMINAL', None):
            # 白名单仅Host可信来源模拟；不能把JSON布尔值当真实认证。
            proof = FixtureAdapter(receipt=svc.receipt).verify(svc.receipt, identity)
            return frame(replace(base, phase=Phase.CONFIRMED if proof else Phase.WAITING,
                                 finish_committed=proof))
        return frame(replace(base, phase=Phase.NO_PENDING))
    except (OSError, ValueError, sqlite3.Error):
        return frame(replace(base, store_ok=False, remaining=None))
    finally:
        if c is not None:
            c.close()  # 关闭只读事务；从不COMMIT业务变更。
        svc._lock.release()

def present(frame):
    s = frame.snapshot
    panel = project(s)  # 11-26原字节fixture；不是Android组件。
    if s.phase is not Phase.QUERYING or s.store_ok is not True:
        return panel
    # 旧project把撤scope/错身份排在QUERYING之前；仅展示包装，不伪造批准。
    count = str(s.remaining) if type(s.remaining) is int else '未知'
    detail = '本地查询仍在途；旧版本或撤回scope不等于远端取消。剩余查询次数：' + count + '。'
    if not s.identity_matches:
        detail += ' 当前身份与旧占位不匹配。'
    if not s.scope_approved:
        detail += ' 当前查询scope未批准；只等待已经进入的调用返回。'
    detail += ' 卡片已隐藏，不取消后端请求。' if s.hidden else ' 卡片显示中。'
    return replace(panel, title='正在查询', detail=detail, query_enabled=False,
                   accessibility='正在查询。' + detail + ' ' + panel.query_label +
                   '，不可请求。' + panel.dismiss_label + '。')
