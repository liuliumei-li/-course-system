"""BM25 关键词检索索引。

为什么需要第二路检索：
向量检索靠语义相似度，对"词形完全不重合"的问法不敏感
（问"哪几类来源"，原文写"外部实体/事物/事件"，一个字都对不上就可能错过）；
BM25 靠词频与逆文档频率，字面对得上就能命中。两者互补。

索引放在内存里，进程级缓存。112 个块构建耗时 < 0.5s，
不值得持久化到磁盘；文档规模上万时再考虑落盘。
"""

import re
import threading
from typing import Any

import jieba
from rank_bm25 import BM25Okapi
from sqlalchemy import select

from app.db.models import Chunk, Document
from app.db.session import SessionLocal

# jieba 默认会往 stderr 打 "Building prefix dict..."，在 PowerShell 里会被
# 当成错误输出（红色），噪音很大。20 = INFO 以上才输出，等于静默加载过程。
jieba.setLogLevel(20)

# 分词时丢掉的东西：纯标点、纯空白、单字虚词
_STOPWORDS = set(
    "的 了 是 和 与 或 在 对 把 被 而 及 等 中 上 下 一个 一种 进行 可以 需要 通过 "
    "我们 你们 他们 这个 那个 什么 怎么 如何 为什么 哪些 哪几 是否".split()
)
_TOKEN_RE = re.compile(r"[\u4e00-\u9fa5a-zA-Z0-9]+")

# course_id -> (BM25 对象, 块列表)。块列表的顺序必须与语料顺序严格一致
_cache: dict[int, tuple[BM25Okapi, list[dict[str, Any]]]] = {}
_lock = threading.Lock()


def tokenize(text: str) -> list[str]:
    """jieba 精确模式分词，过滤标点与停用词。

    为什么不用 jieba.cut_for_search：那是给搜索引擎做二次切分用的，
    会产生大量重叠短词，BM25 打分反而被稀释。
    """
    tokens = []
    for token in jieba.lcut(text):
        token = token.strip().lower()
        if not token or token in _STOPWORDS:
            continue
        if not _TOKEN_RE.fullmatch(token):
            continue
        tokens.append(token)
    return tokens


def _build(course_id: int) -> tuple[BM25Okapi, list[dict[str, Any]]]:
    """从关系库读出该课程所有块，建 BM25 索引。"""
    session = SessionLocal()
    try:
        rows = session.execute(
            select(Chunk, Document.filename)
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.course_id == course_id)
            .order_by(Chunk.document_id, Chunk.chunk_index)
        ).all()
    finally:
        session.close()

    corpus: list[list[str]] = []
    items: list[dict[str, Any]] = []
    for chunk, filename in rows:
        corpus.append(tokenize(chunk.content))
        items.append(
            {
                "chunk_id": f"{chunk.document_id}:{chunk.chunk_index}",
                # document_id 单独留一份：按单份课件过滤时要用它，
                # 从 chunk_id 里切字符串太脆
                "document_id": chunk.document_id,
                "doc_name": filename.rsplit(".", 1)[0],
                "page_no": chunk.page_no,
                # 位置抽象：与向量结果保持同一套字段
                "location_type": chunk.location_type or "page",
                "location_value": chunk.location_value if chunk.location_type == "time" else chunk.location_value or chunk.page_no,
                "text": chunk.content,
                # BM25 命中没有余弦分，统一填 0.0，方便上层做阈值判断时求 max
                "score": 0.0,
            }
        )

    # 空语料会让 BM25Okapi 除零，给个占位
    if not corpus:
        return BM25Okapi([["_"]]), []
    return BM25Okapi(corpus), items


def _get(course_id: int) -> tuple[BM25Okapi, list[dict[str, Any]]]:
    with _lock:
        if course_id not in _cache:
            _cache[course_id] = _build(course_id)
        return _cache[course_id]


def invalidate(course_id: int | None = None) -> None:
    """清缓存。

    索引任务写入新块后必须调用，否则新资料永远搜不到——
    这是内存索引最容易踩的坑。
    """
    with _lock:
        if course_id is None:
            _cache.clear()
        else:
            _cache.pop(course_id, None)


def search(
    query: str, course_id: int, top_k: int = 20, document_id: int | set[int] | None = None
) -> list[dict[str, Any]]:
    """BM25 检索。返回结构与 vector_store.query 保持一致，便于融合。

    document_id 非空时只返回这一份课件的块。过滤放在排序**之前**，
    否则截断后再筛会漏掉本该进榜的块。
    """
    bm25, items = _get(course_id)
    if not items:
        return []

    tokens = tokenize(query)
    if not tokens:
        return []

    scores = bm25.get_scores(tokens)
    # 只要分数 > 0 的（一个词都没命中的块没有意义）。
    # 这里有 document_id 过滤时不能先截断再筛：排在前面的可能是别的课件，
    # 截完再筛会导致结果数目莫名其妙变少。
    ranked = sorted(
        ((i, s) for i, s in enumerate(scores) if s > 0),
        key=lambda pair: pair[1],
        reverse=True,
    )

    results = []
    allowed = document_id if isinstance(document_id, set) else {document_id}
    for index, score in ranked:
        item = dict(items[index])
        if document_id is not None and item["document_id"] not in allowed:
            continue
        item["bm25"] = float(score)
        results.append(item)
        if len(results) >= top_k:
            break
    return results


def count(course_id: int) -> int:
    """该课程建索引的块数，便于调试。"""
    _, items = _get(course_id)
    return len(items)