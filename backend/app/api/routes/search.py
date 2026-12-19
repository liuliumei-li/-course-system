"""纯检索接口：只查资料，不生成回答。

和 /api/chat 的区别：
  - /api/search  : 快（只做 embedding + 向量检索 + 重排），结果确定、可复现
  - /api/chat    : 慢（要调大模型，数秒），有生成不确定性
答辩演示"知识检索"这个功能时，用 /api/search，因为它稳定、看得见分数。
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.deps import (
    assert_course_access,
    get_current_user,
)
from time import perf_counter
from app.services import bm25_index
from app.services.rag.scope import indexed_ids
from app.db.models import Course, User
from app.db.session import get_db
from app.schemas.search import SearchHit, SearchRequest, SearchResponse
from app.services.rag.retriever import retrieve

router = APIRouter()


# 注意这里是 def 而不是 async def —— 故意的：
# embed_in_batches 是阻塞的网络调用，写成 sync 会被 FastAPI 丢进线程池执行，
# 不会卡住事件循环。写成 async def 再调阻塞函数，才是真正的性能灾难。
@router.post("", response_model=SearchResponse, summary="知识检索（不生成回答）")
def search(
    payload: SearchRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SearchResponse:
    # 检索前先确认"这个人能不能看这门课"，否则学生能跨课程检索到别人的资料
    course = db.get(Course, payload.course_id)
    if course is None:
        raise HTTPException(status_code=404, detail=f"课程 {payload.course_id} 不存在")
    assert_course_access(course, user, db)

    started = perf_counter()
    if payload.document_id is not None and payload.document_ids is not None:
        raise HTTPException(400, "请只选择一种课件范围")
    requested = [payload.document_id] if payload.document_id is not None else payload.document_ids
    ids = indexed_ids(db, payload.course_id, requested, payload.media)
    terms = list(dict.fromkeys(bm25_index.tokenize(payload.query)))
    raw = retrieve(payload.query, payload.course_id, min(40, payload.top_k * 2),
                   document_id=ids, mode=payload.mode, rewrite=False,
                   rerank=payload.mode == "hybrid") if ids else []
    hits, seen = [], set()
    for hit in raw:
        body = hit["text"].partition("\n")[2] or hit["text"]
        key = "".join(body.split())
        if key in seen:
            continue
        seen.add(key)
        hits.append(hit)
        if len(hits) >= payload.top_k:
            break
    return SearchResponse(
        terms=terms, elapsed_ms=round(1000 * (perf_counter() - started)),
        query=payload.query,
        course_id=payload.course_id,
        total=len(hits),
        hits=[SearchHit(**hit) for hit in hits],
        document_id=payload.document_id,
    )
