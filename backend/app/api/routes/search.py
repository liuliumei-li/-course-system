"""纯检索接口：只查资料，不生成回答。

和 /api/chat 的区别：
  - /api/search  : 快（只做 embedding + 向量检索，约 100ms），结果确定、可复现
  - /api/chat    : 慢（要调大模型，数秒），有生成不确定性
答辩演示"知识检索"这个功能时，用 /api/search，因为它稳定、看得见分数。
"""

from fastapi import APIRouter

from app.schemas.search import SearchHit, SearchRequest, SearchResponse
from app.services.rag.retriever import retrieve

router = APIRouter()


# 注意这里是 def 而不是 async def —— 故意的：
# embed_in_batches 是阻塞的网络调用，写成 sync 会被 FastAPI 丢进线程池执行，
# 不会卡住事件循环。写成 async def 再调阻塞函数，才是真正的性能灾难。
@router.post("", response_model=SearchResponse, summary="知识检索（不生成回答）")
def search(payload: SearchRequest) -> SearchResponse:
    hits = retrieve(payload.query, payload.course_id, payload.top_k)
    return SearchResponse(
        query=payload.query,
        course_id=payload.course_id,
        total=len(hits),
        hits=[SearchHit(**hit) for hit in hits],
    )