"""会话接口：列表、消息明细、删除。

可见性规则（与需求一致）：
- 学生：只能看/删自己的会话
- 老师：能看**自己课程下所有学生**的会话（用于了解哪些知识点问得多），
        但只能删自己发起的会话，不能删学生的记录
"""

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import assert_course_access, assert_course_owner, get_current_user
from app.db.models import Conversation, Course, CourseMember, Message, User
from app.db.session import get_db
from app.schemas.conversation import ConversationOut, MessageOut

router = APIRouter()


@router.get("", response_model=list[ConversationOut], summary="会话列表（按角色过滤）")
def list_conversations(
    course_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[ConversationOut]:
    """列表本身就是权限边界，不能"全查再让前端过滤"。

    - 学生：只看自己的
    - 老师：看自己课程下所有人的（学情分析），但必须限定课程
      否则一次请求就把全校对话拉走了
    """
    stmt = select(Conversation).order_by(Conversation.id.desc())

    if user.role == "student":
        stmt = stmt.join(Course, Course.id == Conversation.course_id).join(
            CourseMember, CourseMember.course_id == Course.id
        ).where(Conversation.user_id == user.id, CourseMember.user_id == user.id,
                Course.is_published.is_(True))
        if course_id is not None:
            stmt = stmt.where(Conversation.course_id == course_id)
    else:
        if course_id is None:
            return []
        course = db.get(Course, course_id)
        if course is None:
            raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")
        assert_course_owner(course, user)
        stmt = stmt.where(Conversation.course_id == course_id)
    result = []
    for row in db.scalars(stmt):
        item = ConversationOut.model_validate(row)
        item.read_only = row.user_id != user.id
        result.append(item)
    return result


def _load_conversation(conversation_id: int, user: User, db: Session) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail=f"会话 {conversation_id} 不存在")

    course = db.get(Course, conversation.course_id)
    if course is None:
        raise HTTPException(status_code=404, detail="该会话所属课程已删除")
    assert_course_access(course, user, db)

    # 学生只能碰自己的会话；老师在自己的课里可以看所有会话
    if user.role == "student" and conversation.user_id != user.id:
        raise HTTPException(status_code=403, detail="只能查看自己的对话记录")
    return conversation


@router.get("/{conversation_id}/messages", response_model=list[MessageOut], summary="会话消息")
def list_messages(
    conversation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[Message]:
    _load_conversation(conversation_id, user, db)
    return list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.id)     # 消息必须正序，否则前端会倒着显示
        )
    )


class Rename(BaseModel):
    title: str = Field(min_length=1, max_length=80)


@router.patch("/{conversation_id}", response_model=ConversationOut)
def rename_conversation(conversation_id: int, payload: Rename, db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    conversation = _load_conversation(conversation_id, user, db)
    if conversation.user_id != user.id:
        raise HTTPException(403, "只能修改自己的会话")
    if not payload.title.strip():
        raise HTTPException(400, "标题不能为空")
    conversation.title = payload.title.strip()
    db.commit()
    return conversation


@router.delete(
    "/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除会话（只能删自己发起的）",
)
def delete_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    """删除一条会话。

    即使是老师，也只能删"自己发起"的会话——学生问过什么，
    是教学数据，不该被老师一键抹掉。
    """
    conversation = _load_conversation(conversation_id, user, db)
    if conversation.user_id != user.id:
        raise HTTPException(status_code=403, detail="只能删除自己发起的会话")

    db.delete(conversation)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
