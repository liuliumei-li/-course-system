"""会话与消息的出参模型。"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.chat import SourceRef


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    course_id: int
    title: str
    created_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    # 数据库里是 JSON 快照，反序列化后要与 chats.sources 结构一致
    sources: list[SourceRef] | None = None
    latency_ms: int | None = None
    created_at: datetime