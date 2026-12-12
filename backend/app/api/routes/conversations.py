"""会话接口：列表、消息明细、删除。"""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Conversation, Message
from app.db.session import get_db
from app.schemas.conversation import ConversationOut, MessageOut

router = APIRouter()


@router.get("", response_model=list[ConversationOut], summary="会话列表")
def list_conversations(
    course_id: int | None = None, db: Session = Depends(get_db)
) -> list[Conversation]:
    stmt = select(Conversation).order_by(Conversation.id.desc())
    if course_id is not None:
        stmt = stmt.where(Conversation.course_id == course_id)
    return list(db.scalars(stmt))


@router.get("/{conversation_id}/messages", response_model=list[MessageOut], summary="会话消息")
def list_messages(conversation_id: int, db: Session = Depends(get_db)) -> list[Message]:
    if db.get(Conversation, conversation_id) is None:
        raise HTTPException(status_code=404, detail=f"会话 {conversation_id} 不存在")
    return list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.id)     # 消息必须正序，否则前端会倒着显示
        )
    )


@router.delete(
    "/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除会话（连带该会话的所有消息）",
)
def delete_conversation(conversation_id: int, db: Session = Depends(get_db)) -> Response:
    """删除一条历史会话。

    消息由 conversations → messages 的 ON DELETE CASCADE 自动清掉，
    这里只需要删会话本身。
    """
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail=f"会话 {conversation_id} 不存在")

    db.delete(conversation)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)