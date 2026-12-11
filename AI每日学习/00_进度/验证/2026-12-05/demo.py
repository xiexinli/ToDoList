from pathlib import Path
from tempfile import TemporaryDirectory
from workflow import run
import json
with TemporaryDirectory(prefix='note-brief-demo-') as d:
    root=Path(d);(root/'agent.md').write_text('# Agent交付\nMCP连接受控工具。\n先检索，再读取引用。\n输出附URI，不虚构结论。\n',encoding='utf-8')
    print('仅发现:',run(root,'MCP')['status'])
    report=run(root,'MCP',activate=True)
    print('显式激活:',report['status'])
    for item in report['items']:
        print(item['title']);print('要点:', ' / '.join(item['points']));print('引用:',item['citation'])
    print('真实RPC顺序:', ' → '.join(x['request']['method'] for x in report['trace']))
    print('0命中:',run(root,'不存在的主题',activate=True)['status'])
    print('错误参数:',run(root,'',activate=True)['status'])
    Path(__file__).with_name('workflow-trace.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print('usage=不适用；模型自主路由/真实Host技能注册/HTTP未执行')
