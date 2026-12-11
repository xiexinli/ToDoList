"""测试启动真实Uvicorn，仅绑定127.0.0.1，finally回收。"""
from pathlib import Path
import socket,subprocess,sys,time,json
import httpx
E=Path(__file__).resolve().parent
results=[]
def run(name,args):
    cp=subprocess.run(args,cwd=str(E),capture_output=True,text=True,timeout=40)
    (E/(name+'-output.txt')).write_text(cp.stdout+cp.stderr)
    print(cp.stdout+cp.stderr,end='');print(name,'exit',cp.returncode)
    results.append({'name':name,'exit_code':cp.returncode,'command':args})
    assert cp.returncode==0
run('python-tests',[sys.executable,'test_app.py'])
with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
base=f'http://127.0.0.1:{port}'
with (E/'uvicorn.log').open('w') as log:
    proc=subprocess.Popen([sys.executable,'-m','uvicorn','app:app','--host','127.0.0.1','--port',str(port)],cwd=str(E),stdout=log,stderr=log)
    try:
        with httpx.Client(trust_env=False,timeout=1) as c:
            for _ in range(60):
                if proc.poll() is not None:raise RuntimeError('server failed')
                try:
                    if c.get(base+'/health').status_code==200:break
                except httpx.HTTPError:pass
                time.sleep(.05)
            else:raise RuntimeError('server not ready')
        run('node-tests',['/opt/homebrew/bin/node','test_client.mjs',base])
    finally:
        proc.terminate()
        try:proc.wait(timeout=5)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
        print('Uvicorn回收 exit',proc.returncode)
        results.append({'name':'server_cleanup','exit_code':proc.returncode,'reaped':proc.poll() is not None})
(E/'run-results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
