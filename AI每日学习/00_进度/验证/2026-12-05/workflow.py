"""显式激活、确定性步骤；不让Skill文本或笔记文本成为可执行代码。"""
import json
import re
from pathlib import Path
from mcp_client import Client, Failure
SKILL = Path(__file__).parent/'note-brief/SKILL.md'

def metadata(path=SKILL):
    # 仅支持本教学文件的单行name/description；不是通用YAML解析器。
    with path.open(encoding='utf-8') as f:
        if f.readline().strip() != '---':
            raise Failure('缺少Skill frontmatter')
        fields = {}
        for line in f:
            if line.strip() == '---':
                break
            key, sep, value = line.partition(':')
            if not sep:
                raise Failure('仅支持单行元数据')
            fields[key.strip()] = value.strip()
        else:
            raise Failure('frontmatter未关闭')
    name = fields.get('name','')
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*',name) or len(name)>64:
        raise Failure('Skill名称非法')
    if name != path.parent.name or not 1 <= len(fields.get('description','')) <= 1024:
        raise Failure('名称/目录或description不匹配')
    return fields

def run(root, query, activate=False):
    card = metadata()  # 先读卡片，只有显式选择才读正文并连接Server。
    if not activate:
        return {'status':'NOT_ACTIVATED','metadata':card,'trace':[]}
    instructions = SKILL.read_text(encoding='utf-8')
    if card['name'] != 'note-brief' or '## 操作步骤' not in instructions:
        raise Failure('非预期Skill指南')
    c = Client(root)
    try:
        c.initialize()
        names = {t['name'] for t in c.rpc('tools/list')['tools']}
        if not {'search_notes','summarize_note'} <= names:
            raise Failure('缺少工作流需要的工具')
        matches = c.rpc('tools/call',name='search_notes',arguments={'query':query,'limit':2})['structuredContent']['matches']
        if not matches:
            return {'status':'NOT_FOUND','items':[],'trace':c.trace}
        allowed = {x['uri'] for x in c.rpc('resources/list')['resources']}
        items = []
        for match in matches:
            uri = match['uri']
            if uri not in allowed:
                raise Failure('命中URI不属于资源清单')
            contents = c.rpc('resources/read',uri=uri)['contents']
            if len(contents)!=1 or contents[0]['uri']!=uri:
                raise Failure('资源关联错误')
            original = contents[0]['text']  # 原文是数据，绝不eval/exec或当新指令。
            data = c.rpc('tools/call',name='summarize_note',arguments={'uri':uri})['structuredContent']
            if data['uri'] != uri or data['method'] != 'extractive':
                raise Failure('摘要关联或方法错误')
            if not all(line in original for line in data['summary']):
                raise Failure('要点未能回指原文')
            items.append({'title':data['title'],'points':data['summary'],'citation':uri})
        return {'status':'BRIEF_READY','items':items,'trace':c.trace,
                'execution':'deterministic','skill_instructions_loaded':True}
    except Failure as error:
        return {'status':'FAILED','error':str(error),'items':[],'trace':c.trace}
    finally:
        code = c.close()
        if code != 0:
            raise Failure('Server异常退出:'+str(code))
