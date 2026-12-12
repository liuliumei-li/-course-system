"""检索器：把"问题"变成"命中片段列表"。

模式：
  vector —— 只用向量
  hybrid —— 向量 + BM25，加权 RRF 融合（默认）

改写开关（query_rewrite）与模式是正交的两件事，
可以组合出"纯向量+改写""混合+改写"等四种组合，方便做对照实验。
"""

from typing import Any

from app.core.config import get_settings
from app.services import bm25_index, vector_store
from app.services.embedding import embed_in_batches
from app.services.rag import reranker, rewriter

settings = get_settings()


def _vector_search(
    query: str, course_id: int, top_k: int, document_id: int | None = None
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
    document_id: int | None = None,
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

    # 开了重排就要多留候选，给重排留出挑选空间
    fetch_k = max(top_k, settings.rerank_candidates) if use_rerank else top_k

    if mode == "vector":
        hits = _vector_search(search_query, course_id, fetch_k, document_id)
    else:
        candidates = max(fetch_k, settings.hybrid_candidates)
        vector_hits = _vector_search(search_query, course_id, candidates, document_id)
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
    return reranker.rerank(query, hits, top_k)