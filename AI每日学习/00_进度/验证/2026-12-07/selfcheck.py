from pathlib import Path
import json,re,subprocess,concurrent.futures,difflib,sys
root=Path('/Users/alion/DemoProjects/ToDoList/AI每日学习')
ev=root/'00_进度/验证/2026-12-07'
note=root/'03_FDE与Agent/2026-12-07-多智能体协同与Handoff契约.md'
text=note.read_text(encoding='utf-8');ledger=(root/'00_进度/进度.md').read_text(encoding='utf-8')
checks={}
def ck(name,ok):
    checks[name]='PASS' if ok else 'FAIL'
    if not ok:raise AssertionError(name)
today=[str(p) for d in ['01_地基','02_AndroidAI','03_FDE与Agent','05_技能储备'] for p in (root/d).glob('2026-12-07*.md')]
ck('四目录今日唯一主文件',today==[str(note)])
ck('0到5完整章节',re.findall(r'^## ([0-5]) ',text,re.M)==list('012345'))
ck('复述与复盘保持空位','我的复述（留空' in text and '）：\n\n\n## 2' in text and text.endswith('- **一句话复盘**：\n\n'))
embedded=re.search(r'```python\n(.*?)```',text,re.S).group(1)
ck('正文源码与正式文件逐字一致',embedded==(ev/'handoff_demo.py').read_text(encoding='utf-8'))
ck('两次实际运行退出码零',all(json.loads((ev/n).read_text())['exit_code']==0 for n in ['tmp-run.json','formal-run.json']))
out=(ev/'formal-run.stdout.txt').read_text(encoding='utf-8')
ck('真实stdout包括4项拒绝与部分阻塞',out.count('拒绝 ')==4 and '整体 PARTIAL' in out and 'usage 不适用' in out)
ck('台账完成只追加一次',ledger.count('| 2026-12-07 | 03_FDE与Agent · M1-04 |')==1)
ck('队列勾选及下一讲','- [x] 轨道 3 · M1-04' in ledger and '- [ ] 轨道 3 · M2-01' in ledger)
old=(ev/'progress.before.md').read_text(encoding='utf-8')
old_rows=re.findall(r'^\| \d{4}-\d{2}-\d{2} \|.*$',old,re.M)
ck('旧条目与链接首次日期不改',all(row in ledger for row in old_rows))
ck('旧周总结台账不改',old[old.index('## 周总结'):]==ledger[ledger.index('## 周总结'):])
ck('diff吻合',''.join(difflib.unified_diff(old.splitlines(True),ledger.splitlines(True),fromfile='进度.md（修改前）',tofile='进度.md（2026-12-07）'))==(ev/'progress.diff').read_text(encoding='utf-8'))
section=text.split('## 4 动态与机会')[1].split('## 5 ')[0]
ck('动态限量1加1加1',section.count('🔥')==1 and section.count('💼')==1 and section.count('🧰')==1)
sources=json.loads((ev/'sources.json').read_text(encoding='utf-8'))
ck('正文4条真实来源',set(re.findall(r'\]\((https?://[^)]+)\)',text))=={s['url'] for s in sources} and len(sources)==4)
ck('新canonical登记4条',sum(s['url'] in line for line in ledger.splitlines() for s in sources if line.startswith('| 2026-12-07 |'))==4)
draft=(ev/'feishu-draft.txt').read_text(encoding='utf-8')
ck('摘要10行且明确未发送',len(draft.splitlines())==10 and '未发送' in draft)
def fetch(s):
    cmd=['curl','-sL','--max-time','25','-o','/dev/null','-w','%{http_code}',s['url']]
    r=subprocess.run(cmd,capture_output=True,text=True)
    return {'url':s['url'],'command':cmd,'exit_code':r.returncode,'http_code':r.stdout,'stderr':r.stderr}
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(fetch,sources))
ck('正式写后外链4条HTTP200',all(r['exit_code']==0 and r['http_code']=='200' for r in results))
report={'status':'DONE','scope':'仅本日材料、台账与本机自验，不含主智能体独立验收或消息推送',
        'checks':checks,'urls':results,'today_files':today,'next':'M2-01 FastAPI 异步工程骨架与 Pydantic 数据契约',
        'not_executed':['真实LLM自主多Agent','SDK/MCP执行','多worker幂等','网络服务与持久队列','Android/真设备'],
        'usage':'不适用','message_sent':False}
(ev/'selfcheck.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
for name,result in checks.items():print(result,name)
for r in results:print('CURL',r['exit_code'],r['http_code'],r['url'])
print('STATUS DONE（限定产出自验）；飞书未发送；下一讲 M2-01')
