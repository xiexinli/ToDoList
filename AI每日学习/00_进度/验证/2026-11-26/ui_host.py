"""纯UI投影教学夹具：不导入账本、不扣预算、不查询、不生成。"""
from dataclasses import dataclass
from enum import Enum
from typing import Optional

class Phase(Enum):
    RESTORING = '恢复加载'
    WAITING = '待确认'
    QUERYING = '正在查询'
    QUERY_FAILED = '查询失败'
    INSUFFICIENT = '回执证据不足'
    STALE_RECEIPT = '陈旧回执'
    COMMIT_FAILED = '结束提交失败'
    CONFIRMED = '服务层已对账'
    NO_PENDING = '无待确认记录'

@dataclass(frozen=True)
class Snapshot:
    # 只接受服务层快照；不是原始HTTP/JSON回执，也不负责验证真实性。
    phase: Phase = Phase.WAITING
    remaining: Optional[int] = None
    store_ok: bool = True
    scope_approved: bool = False
    identity_matches: bool = True
    finish_committed: bool = False
    hidden: bool = False  # 仅本地卡片可见性，不改变操作生命周期。

@dataclass(frozen=True)
class Panel:
    title: str
    detail: str
    query_label: str
    query_enabled: bool
    dismiss_label: str
    accessibility: str

def project(s: Snapshot) -> Panel:
    valid_budget = type(s.remaining) is int and s.remaining >= 0
    count = str(s.remaining) if valid_budget else '未知'
    enabled = False
    title, detail = '待确认', '尚无可信结束依据，旧操作占位保留。'
    if s.phase is Phase.RESTORING:
        title, detail = '正在恢复', '只加载旧记录，不自动查询、不补额。'
    elif s.store_ok is not True:
        title, detail = '存储不可用', '无法可靠读取账本或预算；不会自动建库或重新生成。'
    elif s.identity_matches is not True or s.phase is Phase.STALE_RECEIPT:
        title, detail = '回执不匹配', '陈旧或其他身份回执不能确认当前操作结束；等待服务层核对。'
    elif s.phase is Phase.CONFIRMED and s.finish_committed is True:
        title, detail = '已确认结束', '服务层已验证同身份终结与释放，并成功提交账本。'
    elif s.phase is Phase.NO_PENDING:
        title, detail = '无待确认记录', '这里只表示当前没有待确认记录，不据此创建新生成。'
    elif s.scope_approved is not True:
        title, detail = '查询未获批准', '只读契约或当前操作scope未批准；不会发起查询。'
    elif s.phase is Phase.QUERYING:
        # 最后一次查询可能已扣至0但仍在途；不能误称已经失败或结束。
        title, detail = '正在查询', '本次额度已由服务层持久扣减；不允许重复点击，失败不退款。'
    elif not valid_budget:
        title, detail = '预算不可读', '未知次数不等于0；等待可靠恢复，不自动补额或查询。'
    elif s.remaining == 0:
        title, detail = '查询次数已用完', '停止继续查询，但后端是否结束仍未确认；不能再次生成或切云。'
    else:
        enabled = True  # 仅展示可请求意图；服务层执行前必须重新校验全部门禁。
        if s.phase is Phase.QUERY_FAILED:
            title, detail = '查询失败，仍待确认', '超时或异常不证明结束；失败次数不退回。'
        elif s.phase is Phase.INSUFFICIENT:
            title, detail = '回执不足，仍待确认', '404或证据不足不证明终结与释放。'
        elif s.phase in (Phase.COMMIT_FAILED, Phase.CONFIRMED):
            title, detail = '结束尚未落账', '账本提交未成功，不能显示已结束或解除占位。'
    query = '查询一次状态（不重新生成）'
    dismiss = '不再显示此卡片（不取消后端请求）'
    visibility = '卡片已隐藏，但这不表示后端已结束。' if s.hidden else '卡片显示中。'
    detail += ' 剩余查询次数：' + count + '。 ' + visibility
    a11y = title + '。' + detail + ' ' + query + ('，可请求。' if enabled else '，不可请求。')
    a11y += ' ' + dismiss + '。'
    return Panel(title, detail, query, enabled, dismiss, a11y)

if __name__ == '__main__':
    cases = [Snapshot(remaining=1, scope_approved=True),
             Snapshot(phase=Phase.QUERYING, remaining=0, scope_approved=True),
             Snapshot(remaining=0, scope_approved=True, hidden=True),
             Snapshot(phase=Phase.CONFIRMED, remaining=0, finish_committed=True)]
    for s in cases:
        p = project(s)
        print(p.title + ' | 查询按钮=' + ('可请求' if p.query_enabled else '不可请求'))
        print(p.detail)
    print('usage=NOT_EXECUTED（无模型调用；业务查询/Android均未执行）')
