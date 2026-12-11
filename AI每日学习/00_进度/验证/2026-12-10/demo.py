"""只生成合成文档，输出可追溯检索候选；没有LLM回答。"""
import json
import sqlite3
import tempfile
from pathlib import Path
from hybrid import Store


def fixtures(root):
    root = Path(root)
    (root / "policy.md").write_text("""# 售后规则
申请退款时，请提供[订单编号](https://example.invalid/order)，客服将在三个工作日内确认。

# 物流说明
- 配送预计两天，物流异常请联系客服。

```python
SECRET_NOT_INDEXED = '这只是代码演示'
```
""", encoding="utf-8")
    (root / "faq.csv").write_text('﻿id,question,answer\n'
        'refund, 如何退钱 , "在订单页提交退钱申请，\n客服核实后按原渠道退回。"\n'
        'tenant,如何申请权限,租户管理员配置访问权限。\n', encoding="utf-8")
    # CSV字段必须符合标准：引号前不留空白；空白清洗在字段读取之后做。
    p = root / "faq.csv"
    p.write_text(p.read_text(encoding="utf-8").replace(', "', ',"'), encoding="utf-8")
    return [root / "policy.md", root / "faq.csv"]


def main():
    with tempfile.TemporaryDirectory(prefix="hybrid-teaching-") as tmp:
        root = Path(tmp)
        store = Store(root / "index.sqlite3")
        try:
            counts = {p.name: store.ingest(p) for p in fixtures(root)}
            print("Python标准库SQLite版本：", sqlite3.sqlite_version)
            print("入库切片：", json.dumps(counts, ensure_ascii=False))
            for query in ("退款", "退钱", "物流", "不存在主题"):
                print(json.dumps({"query": query, "hits": store.retrieve(query)},
                                 ensure_ascii=False, indent=2))
            print("PDF=NOT_EXECUTED；真实embedding=NOT_EXECUTED；LLM=未调用")
        finally:
            store.close()


if __name__ == "__main__":
    main()
