"""标准库教学检索：真实SQLite FTS5；概念计数向量不是模型embedding。"""
import csv
import hashlib
import io
import json
import math
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from pathlib import Path


def clean(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip()


def tokens(text):
    # unicode61不会自动做中文分词；先把中文双字片段用空格分开。
    result = []
    for part in re.findall(r"[a-z0-9_]+|[一-鿿]+", clean(text).lower()):
        if re.fullmatch(r"[一-鿿]+", part) and len(part) > 1:
            result.extend(part[i:i+2] for i in range(len(part)-1))
        else:
            result.append(part)
    return result


# 演示语义维度明确公开；命中只是别名规则，不证明泛化能力。
CONCEPTS = (("退款", "退钱", "refund"), ("物流", "配送", "shipping"),
            ("权限", "租户", "tenant"), ("流式", "sse", "stream"))


def demo_vector(text):
    text = clean(text).lower()
    values = [float(sum(text.count(alias) for alias in group)) for group in CONCEPTS]
    norm = math.sqrt(sum(x*x for x in values))
    return [x/norm if norm else 0.0 for x in values]


@dataclass(frozen=True)
class Chunk:
    source: str
    locator: str
    text: str

    @property
    def key(self):
        # 定位和内容决定ID；更新后旧引用可被识别，不假装内容未变。
        raw = json.dumps([self.source, self.locator, self.text], ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def parse(path):
    path = Path(path)
    if path.suffix.lower() not in (".md", ".csv"):
        raise ValueError("UNSUPPORTED_FORMAT：PDF解析未执行，不把二进制当文本")
    if path.stat().st_size > 1_000_000:
        raise ValueError("FILE_TOO_LARGE")
    raw = path.read_text(encoding="utf-8-sig")  # 真读取合成文件，兼容BOM。
    chunks = []
    if path.suffix.lower() == ".csv":
        reader = csv.DictReader(io.StringIO(raw, newline=""))
        if reader.fieldnames != ["id", "question", "answer"]:
            raise ValueError("BAD_CSV_HEADER")
        ids = set()
        for row in reader:
            if None in row or any(x is None for x in row.values()):
                raise ValueError("BAD_CSV_ROW")
            row = {k: clean(v) for k, v in row.items()}
            if not any(row.values()):
                continue
            if not all(row.values()) or row["id"] in ids:
                raise ValueError("EMPTY_OR_DUPLICATE_CSV_ID")
            ids.add(row["id"])
            chunks.append(Chunk(path.name, "record:"+row["id"],
                                row["question"]+" "+row["answer"]))
    else:
        # Markdown教学子集：标题、段落、列表、链接；围栏代码不进入知识正文。
        heading, fenced, paragraph, start = "正文", None, [], 0
        def flush(end):
            if paragraph:
                chunks.append(Chunk(path.name, f"L{start}-L{end}",
                                    clean(heading+"："+" ".join(paragraph))))
                paragraph.clear()
        for number, line in enumerate(raw.splitlines(), 1):
            fence = re.match(r"^\s*(`{3,}|~{3,})", line)
            if fenced:
                if fence and fence[1][0] == fenced[0] and len(fence[1]) >= len(fenced):
                    fenced = None
                continue
            if fence:
                flush(number-1); fenced = fence[1]; continue
            title = re.match(r"^#{1,6}\s+(.+)$", line)
            if title or not line.strip():
                flush(number-1)
                if title: heading = clean(title[1])
                continue
            text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", line)
            text = re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", "", text)
            text = clean(text.replace("**", "").replace("`", ""))
            if text:
                if not paragraph: start = number
                paragraph.append(text)
        if fenced:
            raise ValueError("UNCLOSED_CODE_FENCE")
        flush(len(raw.splitlines()))
    if len(chunks) > 5000 or any(len(c.text) > 1200 for c in chunks):
        raise ValueError("CHUNK_BUDGET：请按语义边界继续切分")
    return chunks


class Store:
    def __init__(self, db):
        self.db = sqlite3.connect(str(db))
        self.db.row_factory = sqlite3.Row
        self.db.execute("CREATE TABLE IF NOT EXISTS chunks "
                        "(id TEXT PRIMARY KEY, source TEXT, locator TEXT, text TEXT, vector TEXT)")
        # FTS5不可用会真实抛OperationalError；不降级假称全文检索。
        self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(id UNINDEXED, terms)")

    def close(self):
        self.db.close()

    def ingest(self, path):
        chunks = parse(path)  # 先完整解析；失败时不动旧索引。
        source = Path(path).name
        with self.db:  # 删除旧版本与插入新版本在一个SQLite事务内。
            self.db.execute("DELETE FROM search WHERE id IN "
                            "(SELECT id FROM chunks WHERE source=?)", (source,))
            self.db.execute("DELETE FROM chunks WHERE source=?", (source,))
            for c in chunks:
                self.db.execute("INSERT INTO chunks VALUES (?,?,?,?,?)",
                                (c.key, c.source, c.locator, c.text, json.dumps(demo_vector(c.text))))
                self.db.execute("INSERT INTO search VALUES (?,?)", (c.key, " ".join(tokens(c.text))))
        return len(chunks)

    def retrieve(self, query, limit=3, window=5):
        if not isinstance(query, str) or len(query) > 100:
            raise ValueError("BAD_QUERY")
        if not (1 <= limit <= window <= 20):
            raise ValueError("BAD_LIMIT")
        terms = list(dict.fromkeys(tokens(query)))
        if not terms:
            return []
        # SQL参数化只防SQL注入；FTS表达式仍须把每个token转为字面量。
        expression = " OR ".join('"'+t.replace('"', '""')+'"' for t in terms)
        lexical = [r["id"] for r in self.db.execute(
            "SELECT id FROM search WHERE search MATCH ? ORDER BY bm25(search), id LIMIT ?",
            (expression, window))]  # FTS5的bm25越小越好。
        rows = {r["id"]: dict(r) for r in self.db.execute("SELECT * FROM chunks")}
        if len(rows) > 5000:
            raise ValueError("CORPUS_BUDGET：此教学向量分支是线性扫描")
        qv = demo_vector(query)
        similarities = {k: sum(a*b for a, b in zip(qv, json.loads(r["vector"])))
                        for k, r in rows.items()}
        semantic = sorted((k for k, score in similarities.items() if score > 0),
                          key=lambda k: (-similarities[k], k))[:window]
        scores, ranks = {}, {}
        for name, ranking in (("lexical", lexical), ("demo_vector", semantic)):
            for rank, key in enumerate(ranking, 1):
                scores[key] = scores.get(key, 0.0) + 1.0/(60+rank)
                ranks.setdefault(key, {})[name] = rank
        ordered = sorted(scores, key=lambda k: (-scores[k], k))[:limit]
        return [{"id": k, "source": rows[k]["source"], "locator": rows[k]["locator"],
                 "text": rows[k]["text"], "rrf": round(scores[k], 6), "ranks": ranks[k]}
                for k in ordered]
