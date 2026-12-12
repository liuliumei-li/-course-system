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
    assert_document_access,
    get_current_user,
)
from app.db.models import Course, Document, User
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

    # 指定了课件就再核一次归属：防止拿 A 课的课件 id 配 B 课的 course_id
    if payload.document_id is not None:
        document = db.get(Document, payload.document_id)
        if document is None:
            raise HTTPException(
                status_code=404, detail=f"课件 {payload.document_id} 不存在"
            )
        if document.course_id != payload.course_id:
            raise HTTPException(status_code=400, detail="该课件不属于这门课程")
        assert_document_access(document, user, db)

    hits = retrieve(
        payload.query,
        payload.course_id,
        payload.top_k,
        document_id=payload.document_id,
    )
    return SearchResponse(
        query=payload.query,
        course_id=payload.course_id,
        total=len(hits),
        hits=[SearchHit(**hit) for hit in hits],
        document_id=payload.document_id,
    )
