from threading import Event,Thread
from domain_host import Domain,DomainGate
from publish_host import OrderedSource
from snapshot_host import Frame
from ui_host import Snapshot
A=('op-A','account-A','sha256:A','backend-A:g1')
B=('op-B','account-B','sha256:B','backend-B:g2')
auth=[Domain(A,object())]
def factory(d):
    return OrderedSource(d.identity,lambda:Frame(Snapshot(remaining=1,scope_approved=True),d.identity,1))
g=DomainGate(lambda:auth[0],factory);print('绑定A:',g.switch());old=g.capture();print('显示A:',g.publish(g.capture()))
ready,release=Event(),Event();out=[]
def late():
    ready.set()
    if release.wait(2):out.append(g.publish(old))
t=Thread(target=late,daemon=True);t.start()
try:
    assert ready.wait(1);auth[0]=Domain(B,object());print('切B:',g.switch(),'先清面板:',g.panel() is None)
    print('显示B:',g.publish(g.capture()))
finally:release.set();t.join(3)
assert not t.is_alive() and len(out)==1
print('旧A包迟到:',out[0]);auth[0]=Domain(A,object());print('返回A新代际:',g.switch())
print('原A包仍被拒绝:',g.publish(old));auth[0]=None;print('退出账号清显示:',g.panel() is None)
print('usage=NOT_EXECUTED（无模型调用；身份源与展示均为Host夹具）')
