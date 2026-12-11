"""Host域切换协调器；身份源/工厂均为受控fixture，不是真登录或安全隔离。"""
from dataclasses import dataclass
from threading import Lock
from publish_host import OrderedSource, Publisher, Packet
from ledger_host import valid

@dataclass(frozen=True)
class Domain:
    identity: tuple
    session: object  # 每次登录/来源代际新对象；相同账号返回也不是旧代际。
    approved: bool = True

class DomainGate:
    def __init__(self, authority, factory):
        self._authority, self._factory = authority, factory
        self._lock, self._pub = Lock(), Publisher()
        self._domain, self._source, self._used = None, None, set()

    def _read_authority(self):
        try:
            d = self._authority()  # 不接受UI传账号来选择旧数据。
            return d if (isinstance(d, Domain) and valid(d.identity) and
                         d.session is not None and d.approved is True) else None
        except Exception:
            return None

    def _clear(self):
        self._domain, self._source, self._pub = None, None, Publisher()
        # 只清本协调器展示；不触碰业务账本/查询/模型。

    def _allowed(self):
        d = self._read_authority()
        if (d is None or self._domain is None or d.identity != self._domain.identity or
                d.session is not self._domain.session):
            self._clear()
            return False
        return self._source is not None

    def switch(self):
        with self._lock:
            self._clear()  # 先清，再尝试绑定；工厂失败也不能留下旧面板。
            d = self._read_authority()
            if d is None:
                return 'CLEARED_NO_APPROVED_DOMAIN'
            try:
                source = self._factory(d)  # 仅受控服务注册工厂，非UI传入reader。
            except Exception:
                return 'CLEARED_BIND_FAILED'
            if (not isinstance(source, OrderedSource) or source.identity != d.identity or
                    source in self._used):
                return 'CLEARED_WRONG_OR_REUSED_SOURCE'
            latest = self._read_authority()
            if latest is None or latest.identity != d.identity or latest.session is not d.session:
                return 'CLEARED_DOMAIN_CHANGED'
            self._pub.bind(source)
            self._domain, self._source = d, source
            self._used.add(source)  # A→B→A必须是新的source对象，旧A不复活。
            return 'BOUND'

    def capture(self):
        with self._lock:
            if not self._allowed():
                return None
            packet = self._source.capture()  # reader只能新读取，不能发业务请求。
            return packet if self._allowed() else None

    def publish(self, packet):
        with self._lock:
            if not self._allowed():
                return 'CLEARED_DOMAIN_NOT_CURRENT'
            if not isinstance(packet, Packet) or packet.source is not self._source:
                return 'REJECT_OLD_DOMAIN_PACKET'
            result = self._pub.publish(packet)  # 复用昨日排序，今天不重写它。
            return result if self._allowed() else 'CLEARED_DOMAIN_CHANGED'

    def panel(self):
        with self._lock:
            return self._pub.panel() if self._allowed() else None
