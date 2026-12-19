"""依赖注入：从请求头解析当前用户，并做角色/归属判断。

所有权限判断都集中在这一个文件里，路由只写 `Depends(...)`。
这样以后加角色（比如 admin）只改这里，不用去十几个路由里翻 `if role == ...`。
"""

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.models import Conversation, Course, CourseMember, User
from app.db.session import get_db


def _token_from_header(request: Request) -> str | None:
    """从 Authorization: Bearer xxx 里取 token。"""
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def get_current_user(
    request: Request, db: Session = Depends(get_db)
) -> User:
    """解析 token 并取出用户。未登录/过期/用户已删都返回 401。"""
    token = _token_from_header(request)
    if token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未登录，请先登录",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _user_from_token(token, db)


def get_current_user_flexible(
    request: Request, db: Session = Depends(get_db)
) -> User:
    """先看 Header，再看 ?token=。

    为什么需要这个：`<iframe>` 和 `<video>` 这类标签由浏览器自己发请求，
    **没法带 Authorization 头**。课件预览、视频播放都必须走 query 传 token，
    否则鉴权一开，预览就全 401 了。

    代价是 token 会出现在 URL 里（可能进浏览器历史/日志）。
    课程项目可接受；生产环境应改用「短期签名 URL」。
    """
    token = _token_from_header(request) or request.query_params.get("token")
    if not token:
        raise HTTPException(status_code=401, detail="未登录，请先登录")
    return _user_from_token(token, db)


def _user_from_token(token: str, db: Session) -> User:
    payload = decode_access_token(token)
    if payload is None:
        raise HTTPException(status_code=401, detail="登录已过期，请重新登录")

    try:
        user_id = int(payload.get("sub", ""))
    except (TypeError, ValueError):
        raise HTTPException(status_code=401, detail="登录凭证无效")

    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="账号不存在或已被删除")
    return user


def require_teacher(user: User = Depends(get_current_user)) -> User:
    """教师专属操作：建课、传课件、删课件、看学情。"""
    if user.role != "teacher":
        raise HTTPException(status_code=403, detail="该操作需要教师账号")
    return user


def require_student(user: User = Depends(get_current_user)) -> User:
    if user.role != "student":
        raise HTTPException(status_code=403, detail="该操作仅限学生")
    return user


# ---------------------------------------------------------------- 归属判断

def assert_course_owner(course: Course, user: User) -> None:
    """老师只能操作自己名下的课程。

    注意 owner_id 为空的老课程：任何老师都不能动它，
    必须先用迁移脚本把 owner 补上——否则"鉴权"形同虚设。
    """
    if course.owner_id is None:
        raise HTTPException(
            status_code=403,
            detail="该课程尚未绑定教师，请先运行迁移脚本补齐 owner",
        )
    if course.owner_id != user.id:
        raise HTTPException(status_code=403, detail="只能操作自己名下的课程")


def assert_course_access(course: Course, user: User, db: Session) -> None:
    """通用"能否访问这门课"：老师看自己名下，学生看是否已选课。"""
    if user.role == "teacher":
        assert_course_owner(course, user)
        return

    if not course.is_published:
        raise HTTPException(status_code=403, detail="该课程已取消发布")
    member = (
        db.query(CourseMember)
        .filter(CourseMember.user_id == user.id, CourseMember.course_id == course.id)
        .first()
    )
    if member is None:
        raise HTTPException(status_code=403, detail="尚未选修该课程")


def assert_conversation_access(
    conversation: Conversation, user: User, course: Course, db: Session
) -> None:
    """会话可见性：

    - 学生：只能看自己的会话
    - 老师：**该课程下所有学生**的会话都能看（学情分析需要）
    """
    if user.role == "teacher":
        assert_course_owner(course, user)
        return

    if conversation.user_id != user.id:
        raise HTTPException(status_code=403, detail="只能查看自己的对话记录")


def course_of_document(document, db: Session) -> Course:
    """文档 → 所属课程。课件本身没有权限概念，权限都挂在课程上。"""
    course = db.get(Course, document.course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="该课件所属的课程不存在")
    return course


def assert_document_access(document, user: User, db: Session) -> Course:
    """读课件：老师本人或已选课的学生。"""
    course = course_of_document(document, db)
    assert_course_access(course, user, db)
    return course


def assert_document_owner(document, user: User, db: Session) -> Course:
    """改/删课件：仅限课程所属教师。"""
    course = course_of_document(document, db)
    assert_course_owner(course, user)
    return course
