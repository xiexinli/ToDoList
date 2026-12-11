# 2026-12-06 · Agent Skills 与 Context Engineering

## 0 速览
- **轨道3 · M1-03：上下文组织与技能加载。** 技能定位：把任务真正需要的信息放进有限窗口，而不是把资料库、工具清单和聊天历史全部塞进去。
- 今日目标：会写明确的Skill描述，按元信息→正文→参考渐进加载；用可测的预算保护任务、约束与来源。
- 时间：概念25 / 实战45 / 动手20 / 动态20 / 复习10＝120分钟，速览计入概念。
- 实战采用Python3.9标准库：**预算单位是Unicode字符，不是真Token**；用人工检查点示范长会话整理，不声称模型自动压缩或语义无损。

## 1 概念精讲（25 min）
### Context Engineering不只是“写一句好Prompt”
Prompt Engineering主要设计指令；Context Engineering还要决定：当前任务、工具描述、技能指南、外部数据、历史消息、记忆，哪些此刻值得进入窗口，哪些应该保留在外部、需要时再读。

[Anthropic的上下文工程文章](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)强调寻找足够高信号的信息集合。少不是目的，**关键是足够、相关、可追溯**；删除重要约束只会让短Prompt变得危险。

以售后助手为例：你需要订单查询字段、退款审批边界和当前待确认问题，未必需要整段访谈记录，更不需要发布技能的全部正文。把文件保存着与把它放进模型上下文，是两件事。

### 写技能描述：告诉Host何时用，也告诉它何时不用
差描述：`帮助处理业务。`

更明确的描述：`订单售后只读查询的上线准备；不用于执行退款。`

描述包含任务对象、预期结果与关键边界，便于人或支持Skills的Host筛选。描述写得好仍不等于授权；“允许退款”不能从技能文字自动升级成真实业务批准。

**今天显式选择 `order-support`，没有让模型判断选哪个Skill。** 正确性测试只覆盖加载与数据组织，不证明描述提高了模型路由准确率。生产应另用“应触发/不应触发”的任务集测试描述。

### 渐进披露：把加载分成三层
| 层 | 内容 | 何时需要 |
|---|---|---|
| 元信息 | 各技能的name/description | 先知道有哪些可选方法 |
| 指南 | 选中技能的SKILL.md正文 | 确认需要这个方法后 |
| 参考 | 接口说明、例子、详细背景 | 当前步骤确实需要时 |

[Agent Skills规范](https://agentskills.io/specification)给出元信息、指令、支持材料的渐进加载建议。那些Token数是规范中的量级建议，不是今天测出来的usage。技能正文宜简洁，把长参考移到 `references/`，不要建立多层跳转迷宫。

```text
任务：整理售后POC上下文，不执行退款
  → 发现order-support、release-check两张技能卡片
  → 显式选order-support，加载其完整指南
  → 先装入必须保留的检查点+技能卡片+所选指南
  → 再尝试references/api.md、references/history.md
       整篇能放：装入并记来源
       放不下：跳过并报告，不切半篇
  → 如果必需内容也超预算：明确失败，不截断约束
```

### 预算要算什么：别只数正文
真实模型接入需要核对：
`输入Token + 为输出预留的Token + 工具/后续回合余量 ≤ 模型上下文上限`。

输入包括系统指令、消息包装、工具Schema和数据，并不等于文章字数。应使用与实际模型匹配的计量方法，并在调用后记录真实usage。**字符和Token没有固定一一对应关系**，不能拿今天的982字符当982 Token，也不能由它估算真实账单。

本课用Python `len(序列化JSON)`做确定性字符预算，便于零依赖验证加载策略。它包括字段名、目录元信息、来源与格式字符；它不代表模型tokenizer、不测服务端消息模板，也没有真实模型输出预留验证。

### 长会话整理：压缩的是冗余，不是责任
可保留一个人工检查点：
- **task**：当前要交付什么，不是历史所有目标。
- **constraints**：不得越界、尚未批准的动作和重要限制。
- **facts**：已知信息，同时记录source与status；观察事实、夹具和假设不能混写。
- **pending**：还需确认什么，以及问题来自哪里。

原日志和材料留在外部，检查点保留定位。今天的CHECKPOINT是预先人工整理的合成例子；代码检查字段存在、保存它，不自动读整个聊天史生成摘要。

[文章中的Compaction与结构化笔记](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)提醒过度压缩可能丢失关键上下文。若以后用模型生成检查点，还要用真实任务验“关键约束召回、来源保留、待确认项完整”，不能因为摘要短就说压缩成功。

三条容易忘的边界：**技能文字不授予权限；不可变/结构化不等于事实已核实；上下文装得下不等于模型效果已验证。**

- 📝 我的复述（用自己的POC说明哪些信息必须保留，哪些可以按需读取）：


## 2 实战代码（45 min）
### 环境与运行
`/usr/bin/python3` 3.9.6，标准库 `json/re/pathlib/tempfile/unittest`；无pip包、模型令牌或网络业务调用。两个Skill与参考文件由 `seed()`生成在临时目录，退出后清理，不修改已有Skill或用户笔记。

```bash
E='/Users/alion/DemoProjects/ToDoList/AI每日学习/00_进度/验证/2026-12-06'
/usr/bin/python3 -B "$E/context_pack.py"
/usr/bin/python3 -B "$E/test_context_pack.py"
```

### context_pack.py（完整实现和入口）
```python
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
```

### 本机真实输出
```text
发现：order-support, release-check
选择：order-support；其他正文未加载：True
预算报告：{"unit": "Unicode字符（非Token）", "used": 982, "budget": 1600, "mandatory": 854, "loaded": ["order-support/references/api.md"], "skipped": ["references/history.md"]}
检查点保留任务/约束/事实来源/待确认：True
低预算拒绝：必需上下文需要854字符，预算50；请缩小任务或提高预算，不能截断约束
```

本例最终装入 **982个Unicode字符**，预算1600字符，其中必需部分854字符。接口短参考装入，长访谈参考跳过；低预算50字符时明确拒绝。上述数值仅对当前合成数据和JSON格式有效，**不是Token usage或模型效果指标**。

实际8项测试通过，退出码0：渐进加载与参考去重；必需内容超预算拒绝；缺来源/未知Skill拒绝；越界及外链符号链接拒绝；目录内符号链接也拒绝；元信息长度限制；错误检查点类型/布尔预算拒绝；输入文件与检查点不被修改。测试源码与日志见 [当天验证目录](../00_进度/验证/2026-12-06/)。

### 逐行要点
- `catalog()`只提取每个Skill的元信息；不能把所有正文提前加入上下文再说“按需加载”。
- `build()`先装必需检查点、目录卡片与选中指南，再尝试显式列出的参考；参考顺序由Host选择，不是语义检索算法。
- `render()`后的长度才是本例完整输入payload长度；参考超预算就整项撤回，并在report里记录skipped。
- 事实必须包含text/source/status，但有字段不证明来源真实；本例标签明确是夹具，不伪装客户确认。
- 没有执行Skill中的Python或Shell。手写frontmatter读取只支持本例的name/description单行子集，不是通用YAML解析器。

### 未执行与风险
没有运行真实模型、tokenizer、自动技能路由、语义摘要、官方`skills-ref`验证、真实Host技能注册、客户资料或Android。文件路径防误用不等于生产沙箱；任意大文件、恶意并发替换、复杂YAML与真实权限源还需独立工程验证。任务过大先缩小范围，不能默默裁掉约束来“满足预算”。

## 3 动手 / 跨端联想（20 min）
**主任务：写一个自己的任务检查点，仍不使用客户敏感数据。** 10分钟把task/constraints/facts/pending替换为公开或合成POC信息，5分钟调预算观察参考加载，5分钟检查来源与待确认项是否还在。

加测建议：让必需约束变长到超过预算，必须抛BudgetError；把参考顺序调换，观察哪些整项被跳过。不要把source改成“客户已确认”来消除待确认状态。

- **前端/Android**：展示当前加载了哪些参考、哪些未装入，预算不足时给明确原因；用户看见短摘要并不意味着旧任务、授权或原资料已经消失。
- **FDE**：把任务范围、授权边界、事实来源与待澄清项整理成一页，再选工具或模型。下次交给Specialist时，给这份检查点和原文定位，不把整包日志无差别塞进去。

## 4 动态与机会（20 min）
### 新动向（1条）
**ServiceNow-AI：EVA-Bench多语言语音Agent评测扩展。** 文章于2026-12-02发布，将企业场景扩展到多语言，并讨论实体识别、语法/礼貌与跨语言标识符的失败。观察：面向中文客户交付时，不要直接用英文成绩替代本地语言验证；但本次发布的语言列表不含中文，不能说它已经测了中文。[正文](https://huggingface.co/blog/ServiceNow-AI/eva-bench-goes-multilingual)（2026-12-06实读，HTTP200；本课未运行语音评测）

### 岗位观察（1条）
**腾讯：Agent专家工程师/Leader，北京。** 官方API更新时间2026-10-16，要求Agent实际开发/算法积累、分布式系统、团队协作，以及将业务诉求转为技术方案。观察：本课检查点与上下文组织是交付沟通的一个组成部分，不覆盖岗位要求的系统与带队能力。不能把学习材料完成当作已满足招聘条件。[岗位页](https://careers.tencent.com/jobdesc.html?postId=2108441874246316032) / [官方详情API](https://careers.tencent.com/tencentcareer/api/post/ByPostId?postId=2108441874246316032)（2026-12-06实读API，网页200仅壳）

### 其他有价值信息（1条）
**Anthropic：上下文工程、Compaction与结构化笔记。** 原文发布于2025-09-29，是基础方法参考，不是今日新品。优先看“高信号上下文”和“长任务中的Compaction/结构化笔记”，不要把其产品示例当成自己的实测结果。[原文](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)（2026-12-06实读，HTTP200）

阅读：多语言评测8分钟、岗位4分钟、上下文方法8分钟。Skill规范为教学参考续用，首次12-05，不重复当作新增动态。

## 5 明日预告与待复习（10 min）
- **明日M1-04：多智能体协同与Handoff契约。** 用task/约束/事实/待确认信息交接给Specialist，讲角色边界和交接验证，不继续第三天Skills细枝末节。
- 本周日额外W49周总结已按实际七课整理；12-03起路线切到FDE，Android端侧实战仍后置。
- 复习三问：①选技能与授予权限如何分开？②字符预算与真实Token计量有何差异？③压缩时哪些事实、来源与未决问题不能丢？
- 5分钟填复述，3分钟看一次预算拒绝，2分钟准备一份明日可交接的公开POC检查点。
