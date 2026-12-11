"""在/tmp复制教学源码实跑；有界子进程，不安装依赖。"""
import datetime
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parent
results = []
with tempfile.TemporaryDirectory(prefix="m2-03-evidence-", dir="/tmp") as tmp:
    for name in ("hybrid.py", "demo.py", "test_hybrid.py"):
        shutil.copy2(root / name, Path(tmp) / name)
    for name, filename in (("tests", "test_hybrid.py"), ("demo", "demo.py")):
        r = subprocess.run([sys.executable, filename], cwd=tmp,
                           capture_output=True, text=True, timeout=20)
        output = r.stdout+r.stderr
        (root / (name+"-output.txt")).write_text(output, encoding="utf-8")
        print(output, end="")
        print(name+" exit "+str(r.returncode))
        results.append({"name": name, "exit_code": r.returncode,
                        "command": [sys.executable, filename], "cwd": tmp})
record = {"observed_at": datetime.datetime.now().astimezone().isoformat(),
          "results": results, "pdf_dependency_pypdf_present": importlib.util.find_spec("pypdf") is not None,
          "not_executed": ["PDF/OCR/复杂Markdown AST/XLSX", "真实embedding/LLM/业务语料", "HTTP/Android/生产并发与租户鉴权"]}
(root / "run-results.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
sys.exit(0 if all(x["exit_code"] == 0 for x in results) else 1)
