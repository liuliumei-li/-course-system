"""问答接口的请求/响应模型。"""

from typing import Literal
from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    mode: Literal["qa", "explain", "compare", "summary"] = "qa"
    document_ids: list[int] | None = Field(None, min_length=1, max_length=100)
    chunk_id: str | None = Field(None, pattern=r"^[0-9]{1,10}:[0-9]{1,10}$")
    position: int | None = Field(None, ge=0, le=2147483647)
    query: str = Field(min_length=1, max_length=500, description="学生问题")
    course_id: int = Field(description="限定课程，检索与引用都基于它")
    # 可空：不传就新建会话；传了就在该会话里继续（M3-2 做多轮时用）
    conversation_id: int | None = Field(default=None, description="会话 id，可空")


class SourceRef(BaseModel):
    chunk_id: str
    # 文档 id：前端据此拼 /api/documents/{id}/file 打开原文。
    # 可空是为了兼容早期入库、还没有这个字段的历史消息
    document_id: int | None = None
    doc_name: str
    # 老字段，保留兼容；新逻辑读下面两个
    page_no: int = 0
    # 位置：page（页码）或 time（视频起始秒数）
    location_type: str = "page"
    location_value: int = 0
    # 原文片段（已去前缀、已截断到 300 字）。老历史消息没有这个字段，为空字符串
    text: str = ""
    score: float


class AskResponse(BaseModel):
    conversation_id: int
    message_id: int
    answer: str
    refused: bool                    # 是否因"资料里没有"而拒答
    latency_ms: int                  # 端到端耗时，M5 统计用
    sources: list[SourceRef]         # 拒答时为空列表