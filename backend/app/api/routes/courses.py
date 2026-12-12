"""课程接口：创建、列表、以及"给课程上传文档"。

上传接口放在 courses 下，是因为 REST 语义上它是"课程的一个子资源"：
    POST /api/courses/{course_id}/documents
"""

import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.documents import to_document_out
from app.core.config import get_settings
from app.db.models import Conversation, Course, Document
from app.db.session import get_db
from app.schemas.course import CourseCreate, CourseOut
from app.schemas.document import DocumentOut
from app.services import bm25_index, vector_store
from app.services.indexing import index_document

router = APIRouter()
settings = get_settings()

# 白名单而非黑名单：只放行确定认识的格式。
# 后缀 → media_type；视频统一归为 video（内部再按扩展名区分播放类型）
ALLOWED_SUFFIX = {
    ".pdf": "pdf",
    ".pptx": "pptx",
    ".docx": "docx",
    ".mp4": "video",
    ".webm": "video",
    ".mov": "video",
}


@router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED, summary="创建课程")
def create_course(payload: CourseCreate, db: Session = Depends(get_db)) -> Course:
    # 先查重再插入：靠数据库唯一约束报错也行，但那样错误信息对前端不友好
    exists = db.scalar(select(Course).where(Course.code == payload.code))
    if exists is not None:
        raise HTTPException(status_code=409, detail=f"课程代码 {payload.code} 已存在")

    course = Course(**payload.model_dump())
    db.add(course)
    db.commit()          # 提交后 course.id 才有值
    db.refresh(course)   # 拿回数据库生成的 created_at
    return course


@router.get("", response_model=list[CourseOut], summary="课程列表")
def list_courses(db: Session = Depends(get_db)) -> list[Course]:
    return list(db.scalars(select(Course).order_by(Course.id)))


@router.get("/{course_id}", response_model=CourseOut, summary="课程详情")
def get_course(course_id: int, db: Session = Depends(get_db)) -> Course:
    """资料页需要显示课程名，不想为此把整个列表拉一遍。"""
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")
    return course


@router.delete(
    "/{course_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除课程（连带课件、知识块、向量、会话）",
)
def delete_course(course_id: int, db: Session = Depends(get_db)) -> Response:
    """删除整门课。这是破坏性最大的操作，要按"从派生到本源"的顺序清。

    ⚠️ 其中一个坑：conversations.course_id 只是普通整数列，**没有外键**，
    所以删课程不会自动级联删会话，必须显式删。documents.course_id 有
    ON DELETE CASCADE，chunks 会跟着走。
    """
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")

    # 1) 逐份课件清向量与磁盘文件（这些不进数据库，不会级联）
    documents = db.scalars(select(Document).where(Document.course_id == course_id)).all()
    for doc in documents:
        vector_store.delete_document(doc.id)
        for raw in (doc.stored_path, doc.converted_path):
            if raw:
                try:
                    Path(raw).unlink(missing_ok=True)
                except OSError:
                    pass

    # 2) 会话：没有外键，得自己删；messages 有 ON DELETE CASCADE，跟着走
    db.query(Conversation).filter(Conversation.course_id == course_id).delete(
        synchronize_session=False
    )

    # 3) 课程本身（documents → chunks 由数据库级联）
    db.delete(course)
    db.commit()

    # 4) 课程级 BM25 缓存
    bm25_index.invalidate(course_id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{course_id}/documents",
    response_model=DocumentOut,
    status_code=status.HTTP_202_ACCEPTED,   # 202：文件收了，但索引还没做完
    summary="上传文档并触发后台索引",
)
def upload_document(
    course_id: int,
    background: BackgroundTasks,
    file: UploadFile = File(..., description="课程资料，目前支持 PDF"),
    db: Session = Depends(get_db),
) -> Document:
    if db.get(Course, course_id) is None:
        raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIX:
        allowed = " / ".join(sorted(ALLOWED_SUFFIX))
        raise HTTPException(status_code=400, detail=f"暂不支持 {suffix} 格式，目前支持 {allowed}")

    # 落盘用 uuid 文件名：既防同名覆盖，也防用户传 "../../etc/passwd" 这类路径
    target_dir = settings.upload_dir / str(course_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    stored_path = target_dir / f"{uuid4().hex}{suffix}"

    # 流式复制，不把整个文件读进内存（100MB 的课件也不会撑爆内存）
    with stored_path.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    document = Document(
        course_id=course_id,
        filename=file.filename or stored_path.name,  # 展示名保留用户原文件名
        stored_path=str(stored_path),
        file_type=ALLOWED_SUFFIX[suffix],
        media_type=ALLOWED_SUFFIX[suffix],           # 与 file_type 同值，独立字段便于以后分化
        status="pending",
    )
    db.add(document)
    db.commit()
    db.refresh(document)

    # 关键：只把 id 交给后台任务，不传 ORM 对象。
    # 请求结束后 session 就关闭了，传对象会 DetachedInstanceError
    background.add_task(index_document, document.id)

    return document

@router.get(
    "/{course_id}/documents",
    response_model=list[DocumentOut],
    summary="某课程下的文档列表",
)
def list_documents(course_id: int, db: Session = Depends(get_db)) -> list[Document]:
    """按上传时间倒序，最新的在前——符合"我刚传的那个在哪"的心理预期。"""
    if db.get(Course, course_id) is None:
        raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")
    return list(
        db.scalars(
            select(Document)
            .where(Document.course_id == course_id)
            .order_by(Document.id.desc())
        )
    )