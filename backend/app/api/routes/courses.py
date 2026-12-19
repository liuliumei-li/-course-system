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
from app.core.deps import (
    assert_course_access,
    assert_course_owner,
    get_current_user,
    require_student,
    require_teacher,
)
from app.core.clock import school_time
from app.db.models import Conversation, Course, CourseMember, Document, User
from app.db.session import get_db
from app.core.paths import resolve_storage_path, to_storage_relative
from app.schemas.course import CourseCreate, CourseOut, CourseUpdate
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


@router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED, summary="创建课程（教师）")
def create_course(
    payload: CourseCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_teacher),
) -> Course:
    # 先查重再插入：靠数据库唯一约束报错也行，但那样错误信息对前端不友好
    exists = db.scalar(select(Course).where(Course.code == payload.code))
    if exists is not None:
        raise HTTPException(status_code=409, detail=f"课程代码 {payload.code} 已存在")

    # owner_id 必须写：老师只能管自己名下的课，没写就等于没人管
    course = Course(**payload.model_dump(), owner_id=user.id)
    db.add(course)
    db.commit()          # 提交后 course.id 才有值
    db.refresh(course)   # 拿回数据库生成的 created_at
    return course


@router.get("", response_model=list[CourseOut], summary="课程列表（按角色过滤）")
def list_courses(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[Course]:
    """列表本身就是一道权限边界，不能"查全表再过滤给前端"。

    - 教师：自己名下的全部课程（含未发布草稿）
    - 学生：已选修且已发布的课程
    """
    if user.role == "teacher":
        stmt = select(Course).where(Course.owner_id == user.id).order_by(Course.id)
        return list(db.scalars(stmt))

    stmt = (
        select(Course)
        .join(CourseMember, CourseMember.course_id == Course.id)
        .where(CourseMember.user_id == user.id, Course.is_published.is_(True))
        .order_by(Course.id)
    )
    return list(db.scalars(stmt))


@router.get(
    "/available",
    response_model=list[CourseOut],
    summary="可选的课程（学生用：已发布但还没选）",
)
def list_available(
    db: Session = Depends(get_db),
    user: User = Depends(require_student),
) -> list[Course]:
    """学生"选课"入口的数据源。

    没有这个接口，学生会陷入死循环：看不到课 → 没法选课 → 永远看不到课。
    只返回已发布、且尚未选修的课程。

    ⚠️ 这个路由必须定义在 `/{course_id}` **之前**：
    否则 FastAPI 会先匹配到 /{course_id}，把 "available" 当整数解析，直接 422。
    """
    enrolled = select(CourseMember.course_id).where(CourseMember.user_id == user.id)
    stmt = (
        select(Course)
        .where(Course.is_published.is_(True), Course.id.not_in(enrolled))
        .order_by(Course.id)
    )
    return list(db.scalars(stmt))


@router.get("/{course_id}", response_model=CourseOut, summary="课程详情")
def get_course(
    course_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Course:
    """资料页需要显示课程名，不想为此把整个列表拉一遍。"""
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")
    assert_course_access(course, user, db)
    return course


@router.post("/{course_id}/enroll", status_code=status.HTTP_204_NO_CONTENT, summary="学生选课")
def enroll(
    course_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_student),
) -> Response:
    """学生把课程加入自己的列表。未选修的课程既看不到也检索不到。"""
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")
    if not course.is_published:
        raise HTTPException(status_code=403, detail="该课程尚未发布")

    exists = (
        db.query(CourseMember)
        .filter(CourseMember.user_id == user.id, CourseMember.course_id == course_id)
        .first()
    )
    if exists is None:
        db.add(CourseMember(user_id=user.id, course_id=course_id))
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{course_id}/enroll", status_code=status.HTTP_204_NO_CONTENT, summary="退课")
def unenroll(
    course_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_student),
) -> Response:
    db.query(CourseMember).filter(
        CourseMember.user_id == user.id, CourseMember.course_id == course_id
    ).delete(synchronize_session=False)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{course_id}/members", summary="选课名单（教师）")
def list_members(
    course_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_teacher),
) -> list[dict]:
    """教师查看谁选了这门课。学情分析的基础数据。"""
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")
    assert_course_owner(course, user)

    rows = (
        db.query(CourseMember, User)
        .join(User, User.id == CourseMember.user_id)
        .filter(CourseMember.course_id == course_id)
        .order_by(CourseMember.id)
        .all()
    )
    return [
        {"user_id": u.id, "username": u.username, "display_name": u.display_name,
         "joined_at": school_time(m.created_at).isoformat()}
        for m, u in rows
    ]


@router.patch("/{course_id}", response_model=CourseOut, summary="修改课程（教师：改名 / 改简介 / 发布）")
def update_course(
    course_id: int,
    payload: CourseUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_teacher),
) -> Course:
    """只改传进来的字段。

    发布开关走这里：老师建完课、传完课件，再把 is_published 设为 true，
    学生才会在「可选的课程」里看到它——避免学生进到一个空壳课程。
    """
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")
    assert_course_owner(course, user)

    # exclude_unset：没传的字段不动；exclude_none：显式传 null 也不覆盖
    data = payload.model_dump(exclude_unset=True, exclude_none=True)
    for field, value in data.items():
        setattr(course, field, value)

    db.commit()
    db.refresh(course)
    return course


@router.delete(
    "/{course_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除课程（教师，连带课件、知识块、向量、会话）",
)
def delete_course(
    course_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_teacher),
) -> Response:
    """删除整门课。这是破坏性最大的操作，要按"从派生到本源"的顺序清。

    ⚠️ 其中一个坑：conversations.course_id 只是普通整数列，**没有外键**，
    所以删课程不会自动级联删会话，必须显式删。documents.course_id 有
    ON DELETE CASCADE，chunks 会跟着走。
    """
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")
    assert_course_owner(course, user)

    # 1) 逐份课件清向量与磁盘文件（这些不进数据库，不会级联）
    documents = db.scalars(select(Document).where(Document.course_id == course_id)).all()
    for doc in documents:
        vector_store.delete_document(doc.id)
        for raw in (doc.stored_path, doc.converted_path):
            if raw:
                try:
                    resolve_storage_path(raw).unlink(missing_ok=True)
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
    file: UploadFile = File(..., description="课程资料：PDF / PPTX / DOCX / 视频"),
    db: Session = Depends(get_db),
    user: User = Depends(require_teacher),
) -> Document:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")
    assert_course_owner(course, user)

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
        # 存相对 storage 的路径：绝对路径换机器 / 进容器后都找不到文件
        stored_path=to_storage_relative(stored_path),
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
def list_documents(
    course_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[Document]:
    """按上传时间倒序，最新的在前——符合"我刚传的那个在哪"的心理预期。"""
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")
    # 学生必须已选课才能看课件；老师必须是课主
    assert_course_access(course, user, db)
    return list(
        db.scalars(
            select(Document)
            .where(Document.course_id == course_id)
            .order_by(Document.id.desc())
        )
    )