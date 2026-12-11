"""只访问loopback；随机凭据只留内存，数据库和进程用完回收。"""
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import httpx
from fixtures import seed


def main():
    with tempfile.TemporaryDirectory(prefix='tenant-http-') as tmp:
        db = Path(tmp) / 'demo.db'
        keys = seed(db)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0));port=sock.getsockname()[1]
        base='http://127.0.0.1:'+str(port)
        command=[sys.executable,'-c',
            'import sys,uvicorn;from app import create_app;uvicorn.run(create_app(sys.argv[1]),host="127.0.0.1",port=int(sys.argv[2]),log_level="warning",access_log=False)',
            str(db),str(port)]
        with (Path(__file__).parent/'http-server.log').open('w') as log:
            def start():
                proc=subprocess.Popen(command,cwd=str(Path(__file__).parent),stdout=log,stderr=log)
                try:
                    for _ in range(120):
                        if proc.poll() is not None:raise RuntimeError('server exited before ready')
                        try:
                            if httpx.get(base+'/notes',timeout=.2,trust_env=False).status_code==401:return proc
                        except httpx.TransportError:pass
                        time.sleep(.02)
                    raise RuntimeError('server readiness timeout')
                except BaseException:
                    stop(proc);raise
            def stop(proc):
                if proc.poll() is None:proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
            proc=start()
            try:
                with httpx.Client(base_url=base,trust_env=False,timeout=3) as c:
                    a={'X-API-Key':keys['a']};b={'X-API-Key':keys['b']}
                    assert c.post('/notes',headers=b,json={'id':'note-001','text':'B isolated'}).status_code==201
                    assert c.get('/notes/note-001',headers=a).status_code==404
                    assert c.patch('/notes/note-001',headers=a,json={'state':'closed'}).status_code==404
                    assert c.delete('/notes/note-001',headers=a).status_code==404
                    assert c.get('/notes/note-001',headers=b).json()['state']=='open'
                    print('HTTP group1: cross-tenant GET/PATCH/DELETE=404; B unchanged')
                    assert c.post('/notes',headers=a,json={'id':'note-001','text':'A isolated'}).status_code==201
                    assert c.get('/notes',headers=a).json()==[{'id':'note-001','text':'A isolated','state':'open'}]
                    print('HTTP group2: same id in A/B isolated; list filtered')
                    assert c.get('/notes').status_code==401
                    assert c.post('/notes',headers={'X-API-Key':keys['reader']},json={'id':'note-002','text':'x'}).status_code==403
                    print('HTTP group3: missing credential=401; insufficient scope=403')
                    assert c.get('/notes?tenant_id=b',headers=a).status_code==400
                    assert c.post('/notes',headers=a,json={'id':'note-002','text':'x','tenant_id':'b'}).status_code==422
                    print('HTTP group4: tenant query=400; body=422')
                    assert c.patch('/notes/note-001',headers=a,json={'state':'closed'}).status_code==200
                stop(proc)
                print('first Uvicorn reaped:',proc.returncode)
                proc=start()
                with httpx.Client(base_url=base,trust_env=False,timeout=3) as c:
                    assert c.get('/notes/note-001',headers=a).json()['state']=='closed'
                    assert c.get('/notes/note-001',headers=b).json()['state']=='open'
                    assert c.patch('/notes/note-001',headers=a,json={'state':'open'}).status_code==409
                print('HTTP group5: process restart kept keys+tenant records+closed terminal; reopen=409')
                print('RESULT loopback HTTP PASS; random API keys never printed; JWT/LLM NOT_EXECUTED')
            finally:
                stop(proc);print('final Uvicorn reaped:',proc.returncode)

if __name__=='__main__':main()
