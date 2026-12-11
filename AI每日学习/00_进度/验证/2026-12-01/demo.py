from threading import Event,Thread
from publish_host import Publisher,OrderedSource
from snapshot_host import Frame
from ui_host import Snapshot,Phase
I=('op-1','account-A','sha256:fixture','backend-A:generation-1')
box=[Frame(Snapshot(remaining=1,scope_approved=True),I,1)]
source=OrderedSource(I,lambda:box[0]);pub=Publisher();pub.bind(source)
old=source.capture();ready,release=Event(),Event();out=[]
def delay():
    ready.set()
    if release.wait(2):out.append(pub.publish(old))
t=Thread(target=delay,daemon=True);t.start()
try:
    assert ready.wait(1)
    box[0]=Frame(Snapshot(phase=Phase.QUERYING,remaining=0,scope_approved=True),I,1)
    new=source.capture();print('两个帧Current版本:',old.frame.version,new.frame.version)
    print('新包先发布:',pub.publish(new),'序号',new.seq)
finally:release.set();t.join(3)
assert not t.is_alive() and len(out)==1
print('旧包后到:',out[0],'序号',old.seq)
print('最终UI模型:',pub.panel().title,'查询可请求:',pub.panel().query_enabled)
new_source=OrderedSource(I,lambda:box[0]);pub.bind(new_source)
print('服务代际切换先清面板:',pub.panel() is None)
print('usage=NOT_EXECUTED（无模型调用；不是Android渲染）')
