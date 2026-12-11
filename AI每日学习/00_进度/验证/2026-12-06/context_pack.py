"""Python3.9标准库教学Host：显式选Skill，不执行Skill内指令或代码。"""
import json
import re
import tempfile
from pathlib import Path


class BudgetError(ValueError):
    pass


def safe_file(root, relative):
    """读取边界由Host限定；不接受绝对路径或越界/符号链接目标。"""
    root = Path(root).resolve()
    relative = Path(relative)
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('拒绝越界路径')
    candidate = root
    for part in relative.parts:
        candidate = candidate / part
        if candidate.is_symlink():
            raise ValueError('拒绝符号链接组件')
    target = candidate.resolve()
    if root not in target.parents or not target.is_file():
        raise ValueError('文件不在允许目录内或不存在')
    return target


def catalog(root):
    """只扫描一层，逐行读取到frontmatter末尾，不加载任何正文。"""
    result = []
    for directory in sorted(Path(root).iterdir()):
        if not directory.is_dir():
            continue
        path = safe_file(root, directory.name + '/SKILL.md')
        metadata = {}
        with path.open(encoding='utf-8') as stream:
            if stream.readline().strip() != '---':
                raise ValueError('缺少frontmatter起始标记')
            for _ in range(20):
                line = stream.readline()
                if line.strip() == '---':
                    break
                key, sep, value = line.rstrip('\n').partition(':')
                if not sep or key not in ('name', 'description'):
                    raise ValueError('教学解析器只接受name/description单行字段')
                if key in metadata:
                    raise ValueError('元数据字段重复')
                metadata[key] = value.strip()
            else:
                raise ValueError('frontmatter超过20行')
        if set(metadata) != {'name', 'description'} or not all(metadata.values()):
            raise ValueError('元数据不完整')
        if metadata['name'] != directory.name or not re.fullmatch('[a-z0-9]+(?:-[a-z0-9]+)*', directory.name):
            raise ValueError('名称与目录不匹配')
        if len(metadata['name']) > 64 or len(metadata['description']) > 1024:
            raise ValueError('Skill元数据超过格式长度限制')
        result.append(metadata)
    return result


def render(pack):
    # 预算包含JSON字段名、目录元数据、换行与来源，不只是正文长度。
    return json.dumps(pack, ensure_ascii=False, indent=2)


def build(root, selected, checkpoint, budget, references=()):
    """budget是Python Unicode字符数，不是真Token预算。"""
    if not isinstance(budget, int) or isinstance(budget, bool) or budget < 1:
        raise ValueError('预算必须为正整数')
    if not isinstance(checkpoint, dict) or not isinstance(checkpoint.get('task'), str):
        raise ValueError('检查点必须是对象且任务必须是文本')
    for key in ('constraints', 'pending'):
        values = checkpoint.get(key)
        if not isinstance(values, list) or not values or not all(
                isinstance(x, str) and x.strip() for x in values):
            raise ValueError('约束与待确认项必须是非空文本列表')
    for key in ('task', 'constraints', 'facts', 'pending'):
        if key not in checkpoint or not checkpoint[key]:
            raise ValueError('检查点缺少必需项：' + key)
    if not isinstance(checkpoint['facts'], list) or any(
        not isinstance(f, dict) or not all(isinstance(f.get(k), str) and f[k].strip()
                                        for k in ('text', 'source', 'status'))
        for f in checkpoint['facts']
    ):
        raise ValueError('事实必须携带text/source/status')
    available = catalog(root)
    if selected not in [m['name'] for m in available]:
        raise ValueError('未找到显式选择的Skill')
    skill_root = Path(root) / selected
    # 第二层：只加载已选择的完整指南，不给其他Skill加载正文。
    guide = safe_file(skill_root, 'SKILL.md').read_text(encoding='utf-8')
    pack = {'checkpoint': checkpoint, 'catalog': available,
            'active_skill': {'name': selected, 'source': selected + '/SKILL.md',
                             'instructions': guide}, 'references': []}
    mandatory_size = len(render(pack))
    if mandatory_size > budget:
        raise BudgetError('必需上下文需要%d字符，预算%d；请缩小任务或提高预算，不能截断约束' %
                          (mandatory_size, budget))
    skipped = []
    # 第三层：Host显式传入参考清单，依次整篇装入或跳过，禁止半篇截断。
    for relative in dict.fromkeys(references):
        path = safe_file(skill_root, relative)
        candidate = {'source': selected + '/' + relative,
                     'content': path.read_text(encoding='utf-8')}
        pack['references'].append(candidate)
        if len(render(pack)) > budget:
            pack['references'].pop()
            skipped.append(relative)
    text = render(pack)
    return text, {'unit': 'Unicode字符（非Token）', 'used': len(text),
                  'budget': budget, 'mandatory': mandatory_size,
                  'loaded': [r['source'] for r in pack['references']], 'skipped': skipped}


CHECKPOINT = {
    'task': '为订单售后助手整理上线前的上下文，不执行退款。',
    'constraints': ['只读模拟资料；不联网；退款必须另获授权。',
                    '用户尚未填写学习复述，不能标记已学。'],
    'facts': [{'text': 'POC当前只实现只读订单查询。',
               'source': 'fixture:客户访谈记录#决定-1', 'status': '教学夹具，非客户事实'}],
    'pending': ['待客户确认退款审批人；来源：fixture:访谈记录#问题-2']
}


def seed(root):
    """生成两个教学Skill，保存在普通学习目录，不注册任何真实Host。"""
    fixtures = {
        'order-support/SKILL.md': '---\nname: order-support\ndescription: 订单售后只读查询的上线准备；不用于执行退款。\n---\n# 订单售后准备\n核对任务、约束与待确认项；只读资料不能授权退款。\n需要接口字段时读references/api.md；需要背景时读references/history.md。\n',
        'order-support/references/api.md': '# 接口草案\n模拟字段order_id、status；金额单位待确认，不能猜。\n',
        'order-support/references/history.md': '# 原始访谈占位\n' + '冗余讨论，保留在外部文件而非核心上下文。\n' * 100,
        'release-check/SKILL.md': '---\nname: release-check\ndescription: 部署检查清单；只用于服务发布，不用于售后业务。\n---\n# 发布指南\nUNSELECTED_BODY：本轮不应加载这个正文。\n'
    }
    for relative, content in fixtures.items():
        p = Path(root) / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding='utf-8')


def demo():
    with tempfile.TemporaryDirectory(prefix='context-skills-') as temp:
        root = Path(temp)
        seed(root)
        text, report = build(root, 'order-support', CHECKPOINT, 1600,
                             ['references/api.md', 'references/history.md'])
        print('发现：' + ', '.join(m['name'] for m in catalog(root)))
        print('选择：order-support；其他正文未加载：' + str('UNSELECTED_BODY' not in text))
        print('预算报告：' + json.dumps(report, ensure_ascii=False))
        print('检查点保留任务/约束/事实来源/待确认：' +
              str(json.loads(text)['checkpoint'] == CHECKPOINT))
        try:
            build(root, 'order-support', CHECKPOINT, 50)
        except BudgetError as error:
            print('低预算拒绝：' + str(error))
        return text


if __name__ == '__main__':
    demo()
