"""检索器：把"问题"变成"命中片段列表"。

支持两种模式：
  vector —— 只用向量（M2 时的行为）
  hybrid —— 向量 + BM25，用 RRF 融合（默认）

为什么融合用 RRF 而不是"分数直接相加"：
余弦相似度是 0–1，BM25 分数可以到 30+，直接相加等于让 BM25 独裁。
RRF 只看名次不看分数，天然免疫两种分数的尺度差异。
"""

from typing import Any

from app.core.config import get_settings
from app.services import bm25_index, vector_store
from app.services.embedding import embed_in_batches

settings = get_settings()


def _vector_search(query: str, course_id: int, top_k: int) -> list[dict[str, Any]]:
    """向量检索。

    问题也要用"同一个模型"编码，否则向量空间不一致，检索必然失效。
    这是 RAG 里最容易犯又最难查的错：换了 embedding 模型忘了重建索引。
    """
    query = query.strip()
    if not query:
        return []
    query_embedding = embed_in_batches([query])[0]
    return vector_store.query(query_embedding, course_id=course_id, top_k=top_k)


def _rrf_fuse(
    rankings: list[list[dict[str, Any]]],
    top_k: int,
    k: int,
    weights: list[float] | None = None,
) -> list[dict[str, Any]]:
    """加权倒数排名融合（Weighted RRF）。

    每个块的得分 = Σ weight_i / (k + 名次_i)，只累加它出现过的那些路。
    k 越大，名次之间的差距越平缓；k=60 是文献里的常用值。

    为什么要加权：实测等权融合时，BM25 会把"在两路里都靠前但语义无关"的块
    顶到第一（它拿了两份分），从而挤掉向量排第一的正确答案。
    中文课件每页只有两三百字、常用词到处出现，BM25 的噪声明显更大，
    所以默认给它 0.3 的权重（见 config.rrf_bm25_weight）。

    融合后保留"第一次见到这个块时"的完整字段——向量那一路排在
    rankings[0]，所以带余弦分的版本优先被保留。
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
        # rrf 供调试观察；score 仍是余弦相似度（BM25 命中的为 0.0）
        item["rrf"] = round(score, 5)
        merged.append(item)
    return merged


def retrieve(
    query: str,
    course_id: int,
    top_k: int | None = None,
    mode: str | None = None,
) -> list[dict[str, Any]]:
    """在线检索的唯一入口。

    query     : 用户原问题（改写留到 M5-3）
    course_id : 课程隔离边界，必须传，防止跨课程串味
    top_k     : 默认取配置里的 retrieve_top_k（10）
    mode      : "vector" / "hybrid"；不传则用配置里的 retrieval_mode
    """
    top_k = top_k or settings.retrieve_top_k
    mode = mode or settings.retrieval_mode

    if mode == "vector":
        return _vector_search(query, course_id, top_k)

    # 混合：两路各取更多候选（默认 20），融合后再截到 top_k
    candidates = max(top_k, settings.hybrid_candidates)
    vector_hits = _vector_search(query, course_id, candidates)
    keyword_hits = bm25_index.search(query, course_id, candidates)

    # 某一路全空时直接返回另一路，省一次融合
    if not keyword_hits:
        return vector_hits[:top_k]
    if not vector_hits:
        return keyword_hits[:top_k]

    return _rrf_fuse(
        [vector_hits, keyword_hits],
        top_k,
        settings.rrf_k,
        weights=[settings.rrf_vector_weight, settings.rrf_bm25_weight],
    )