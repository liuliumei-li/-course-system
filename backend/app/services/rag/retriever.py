"""检索器：把"问题"变成"命中片段列表"。

这一层存在的意义：M2 的 /api/search 和 M3 的 /api/chat 都要用检索，
但两者关心的东西不同——
  - M2 要全部召回结果和分数（用于展示"检索到了什么"）
  - M3 只要最相关的几块拼进 prompt（太多反而干扰模型）
所以把"检索"抽出来，参数由调用方决定，而不是各写一遍。
"""

from typing import Any

from app.core.config import get_settings
from app.services import vector_store
from app.services.embedding import embed_in_batches

settings = get_settings()


def retrieve(query: str, course_id: int, top_k: int | None = None) -> list[dict[str, Any]]:
    """在线检索的唯一入口。

    query     : 用户原问题，不做改写（改写留到 M5 优化）
    course_id : 课程隔离边界，必须传，防止跨课程串味
    top_k     : 默认取配置里的 retrieve_top_k（10）
    """
    query = query.strip()
    if not query:
        return []

    # 1. 问题也要用"同一个模型"编码，否则向量空间不一致，检索必然失效。
    #    这是 RAG 里最容易犯又最难查的错：换了 embedding 模型忘了重建索引
    query_embedding = embed_in_batches([query])[0]

    # 2. 交给向量库做余弦检索，命中自带 doc_name / page_no / score
    return vector_store.query(
        query_embedding,
        course_id=course_id,
        top_k=top_k or settings.retrieve_top_k,
    )