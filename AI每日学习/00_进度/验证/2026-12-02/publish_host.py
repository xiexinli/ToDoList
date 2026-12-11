"""Host发布门禁：有序新读取+域绑定；不query、不扣额，不是真UI线程或认证。"""
from dataclasses import dataclass
from threading import Lock
from snapshot_host import Frame, present
from ledger_host import valid

@dataclass(frozen=True)
class Packet:
    source: object
    seq: int
    frame: object

class OrderedSource:
    def __init__(self, identity, reader):
        if not valid(identity):
            raise ValueError('完整操作身份必填')
        self.identity, self.reader = identity, reader
        self._serial, self._seq, self._issued = Lock(), 0, {}

    def capture(self):
        # 所有本source采集经过此锁。reader须立即新读取，不得返回缓存旧Frame。
        # reader可接lambda: read_frame(svc)，其内部仍持原服务锁+只读事务。
        with self._serial:
            try:
                f = self.reader()
            except Exception:
                f = None  # 失败新包会清显示；不生成业务请求。
            self._seq += 1
            p = Packet(self, self._seq, f)
            self._issued[p.seq] = p  # 不提供“给任意旧Frame补一个新seq”的API。
            return p

    def consume(self, p):
        with self._serial:
            if self._issued.get(p.seq) is not p:
                return False  # dataclasses.replace伪造序号/内容也不是原签发对象。
            del self._issued[p.seq]
            return True

class Publisher:
    def __init__(self):
        self._lock, self._source = Lock(), None
        self._seq, self._version, self._panel = 0, -1, None

    def bind(self, source):
        if not isinstance(source, OrderedSource):
            raise TypeError('需要显式来源域')
        with self._lock:
            if source is self._source:
                return False  # 同域重复绑定不能重置高水位洗新旧包。
            self._source = source  # 新对象代表新域/新服务代际，旧包不能跨入。
            self._seq, self._version, self._panel = 0, -1, None
            return True  # 切域先清旧面板，不能短暂展示上个账号数据。

    def publish(self, p):
        with self._lock:  # 比较和赋值同一临界区；不调用任何UI回调。
            if (not isinstance(p, Packet) or self._source is None or p.source is not self._source or
                    type(p.seq) is not int or p.seq <= 0 or not p.source.consume(p)):
                return 'REJECT_SOURCE_OR_PACKET'
            if p.seq <= self._seq:
                return 'REJECT_OLD_OR_DUPLICATE'
            self._seq = p.seq  # 失败新帧也推进采集高水位，防旧有效帧复活。
            f = p.frame
            if (not isinstance(f, Frame) or f.identity != self._source.identity or
                    type(f.version) is not int or f.version < 0 or f.version < self._version):
                self._panel = None
                return 'CLEARED_INVALID_OR_STALE'
            self._version = f.version
            try:
                self._panel = present(f)  # 旧纯展示包装；仅生成模型，不渲染真实UI。
            except Exception:
                self._panel = None
                return 'CLEARED_RENDER_MODEL_ERROR'
            return 'PUBLISHED'

    def panel(self):
        with self._lock:
            return self._panel  # frozen Panel；None表示清显示，不表示业务已结束。
