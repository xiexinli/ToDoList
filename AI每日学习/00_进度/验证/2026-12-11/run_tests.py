import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
root=Path(__file__).resolve().parent
results=[]
with tempfile.TemporaryDirectory(prefix='m2-04-',dir='/tmp') as tmp:
    for n in ['app.py','fixtures.py','test_app.py','verify_http.py']:
        shutil.copy2(root/n,Path(tmp)/n)
    for label,script in [('unit','test_app.py'),('http','verify_http.py')]:
        p=subprocess.run([sys.executable,script],cwd=tmp,capture_output=True,text=True,timeout=30)
        text=p.stdout+p.stderr
        (root/(label+'-output.txt')).write_text(text,encoding='utf-8')
        print(text);print(label+' exit='+str(p.returncode))
        results.append({'name':label,'exit_code':p.returncode,'command':[sys.executable,script]})
    log=Path(tmp)/'http-server.log'
    if log.exists():shutil.copy2(log,root/'http-server.log')
(root/'run-results.json').write_text(json.dumps({'owner':'DHwork主接管，教练超时','observed_at':datetime.now().astimezone().isoformat(),'results':results,'tmp_cleaned':True},ensure_ascii=False,indent=2))
sys.exit(0 if all(r['exit_code']==0 for r in results) else 1)
