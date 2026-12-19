"""检索器：把"问题"变成"命中片段列表"。

模式：
  vector —— 只用向量
  hybrid —— 向量 + BM25，加权 RRF 融合（默认）

改写开关（query_rewrite）与模式是正交的两件事，
可以组合出"纯向量+改写""混合+改写"等四种组合，方便做对照实验。
"""

import re
from typing import Any

from app.core.config import get_settings
from app.services import bm25_index, vector_store
from app.services.embedding import embed_in_batches
from app.services.rag import reranker, rewriter

settings = get_settings()

_FOLLOW_UP = re.compile(
    r"^(?:那[么]?|请问|请)?(?:它|这个|上述|刚才提到的|前者|后者|其中|第[一二三四五六七八九十0-9]+[层点个项步种条]|再举个例子|详细说说)"
)


def contextual_query(query: str, history: list[dict[str, str]] | None) -> str:
    """只为省略主题的追问补上最近的独立问题，避免连续追问丢失主题。"""
    if history and _FOLLOW_UP.match(query.strip()):
        ordinal = re.search(r"第([一二三四五六七八九1-9])[点个项步种条]", query)
        if ordinal and history[-1]["role"] == "assistant":
            key = ordinal[1]
            number = int(key) if key.isdigit() else "一二三四五六七八九".index(key) + 1
            match = re.search(rf"(?m)^\s*{number}[、.)）]\s*([^\n]{{2,64}})", history[-1]["content"])
            if match:
                query = re.sub(r"\[\d+\]", "", match[1]) + " " + query
        for message in reversed(history):
            topic = message["content"].strip()
            if message["role"] == "user" and topic and not _FOLLOW_UP.match(topic):
                return f"{topic} {query}"
    return query


def _bridge_pages(hits: list[dict], candidates: list[dict]) -> list[dict]:
    """同一课件的两页夹着一张遗漏的幻灯片时，让它也参加重排。"""
    pages = {
        (h["chunk_id"].split(":")[0], h["page_no"])
        for h in hits if h.get("location_type") == "page"
    }
    gaps = {(doc, n + 1) for doc, n in pages if (doc, n + 2) in pages} - pages
    extra = []
    for item in candidates:
        key = (item["chunk_id"].split(":")[0], item["page_no"])
        if item.get("location_type") == "page" and key in gaps:
            extra.append(item)
            gaps.remove(key)
    return hits + extra


def best_score(hits: list[dict[str, Any]]) -> float:
    """取候选池里最高的余弦相似度，用于拒答判断。

    两个坑：
    1. 混合检索后不能再用 hits[0]["score"]：排序依据是 RRF，第一名可能是
       BM25 命中的块（余弦分 0.0），拿它判断会"永远拒答"。
    2. 开了重排后，还要用 pool_best：重排分是 sigmoid 值，和 0.48 的余弦阈值
       不是同一个尺度；而且重排会把某些余弦高分但排序靠后的块挤出前 5，
       如果只看返回的 5 条，拒答行为会莫名其妙地变化。
    """
    return max(
        (float(h.get("pool_best") or h["score"]) for h in hits),
        default=0.0,
    )


def lacks_evidence(hits: list[dict[str, Any]]) -> bool:
    return not hits or best_score(hits) < settings.min_relevance_score


def _vector_search(
    query: str, course_id: int, top_k: int, document_id: int | set[int] | None = None
) -> list[dict[str, Any]]:
    """向量检索。问题必须用同一个 embedding 模型编码，否则向量空间不一致。"""
    query = query.strip()
    if not query:
        return []
    query_embedding = embed_in_batches([query])[0]
    return vector_store.query(
        query_embedding, course_id=course_id, top_k=top_k, document_id=document_id
    )


def _rrf_fuse(
    rankings: list[list[dict[str, Any]]],
    top_k: int,
    k: int,
    weights: list[float] | None = None,
) -> list[dict[str, Any]]:
    """加权倒数排名融合。

    得分 = Σ weight_i / (k + 名次_i)。用名次而不是分数，是因为
    余弦是 0–1、BM25 能到 30+，直接相加等于让 BM25 独裁。
    权重默认 1.0 : 0.1（由 scripts/tune_rrf.py 扫出来）。
    """
    scores: dict[str, float] = {}
    pool: dict[str, dict[str, Any]] = {}

    for index, ranking in enumerate(rankings):
        weight = weights[index] if weights and index < len(weights) else 1.0
        for rank, hit in enumerate(ranking, start=1):
            chunk_id = hit["chunk_id"]
            scores[chunk_id] = scores.get(chunk_id, 0.0) + weight / (k + rank)
            pool.setdefault(chunk_id, hit)

    ordered = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)[:top_k]

    merged: list[dict[str, Any]] = []
    for chunk_id, score in ordered:
        item = dict(pool[chunk_id])
        item["rrf"] = round(score, 5)
        merged.append(item)
    return merged


def retrieve(
    query: str,
    course_id: int,
    top_k: int | None = None,
    mode: str | None = None,
    rewrite: bool | None = None,
    history: list[dict[str, str]] | None = None,
    rerank: bool | None = None,
    document_id: int | set[int] | None = None,
) -> list[dict[str, Any]]:
    """在线检索的唯一入口。

    mode        : "vector" / "hybrid"，不传则跟随配置
    rewrite     : 是否先做查询改写，不传则跟随配置
    history     : 最近几轮对话，供改写补全"它""这个"之类的指代
    rerank      : 是否用交叉编码器重排，不传则跟随配置
    document_id : 只在这一份课件里检索（"本课件检索"）；None 表示整个课程

    重排的位置很讲究：**在融合之后、截断之前**。
    先取 20 个候选（RRF 排序），再让交叉编码器挑出最像答案的 5 个；
    如果先截到 5 再重排，可选的余地就没了，等于白排。
    """
    top_k = top_k or settings.retrieve_top_k
    mode = mode or settings.retrieval_mode
    use_rewrite = settings.query_rewrite if rewrite is None else rewrite
    use_rerank = settings.rerank_enabled if rerank is None else rerank

    # 改写只影响"拿去检索的那句话"，原问题仍然用于拼 prompt
    search_query = (
        rewriter.rewrite_query(query, history) if use_rewrite else query
    )
    if search_query == query:
        search_query = contextual_query(query, history)

    # 开了重排就要多留候选，给重排留出挑选空间
    fetch_k = max(top_k, settings.rerank_candidates) if use_rerank else top_k

    if mode == "keyword":
        return bm25_index.search(search_query, course_id, top_k, document_id)
    if mode == "vector":
        hits = _vector_search(search_query, course_id, fetch_k, document_id)
    else:
        candidates = max(fetch_k, settings.hybrid_candidates)
        # 额外候选仅供补页，不改变原有 RRF 排名或调用次数。
        pool = _vector_search(search_query, course_id, candidates * 2 if use_rerank else candidates, document_id)
        vector_hits = pool[:candidates]
        keyword_hits = bm25_index.search(
            search_query, course_id, candidates, document_id
        )

        if not keyword_hits:
            hits = vector_hits[:fetch_k]
        elif not vector_hits:
            hits = keyword_hits[:fetch_k]
        else:
            hits = _rrf_fuse(
                [vector_hits, keyword_hits],
                fetch_k,
                settings.rrf_k,
                weights=[settings.rrf_vector_weight, settings.rrf_bm25_weight],
            )

    if not use_rerank:
        return hits[:top_k]

    # 重排失败（模型没下下来/环境不支持）时自动退回原顺序，不影响可用性
    if mode != "vector":
        hits = _bridge_pages(hits, pool)
    return reranker.rerank(search_query, hits, top_k)
