"""文档出参。status 是前端轮询的唯一依据。"""

from app.core.clock import SchoolTime

from pydantic import BaseModel, ConfigDict


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    course_id: int
    filename: str
    file_type: str
    # pdf / pptx / docx / video —— 前端据此决定用哪种查看器
    media_type: str = "pdf"
    page_count: int
    # 视频时长（秒），非视频为 None
    duration_sec: float | None = None
    chunk_count: int
    # pending / parsing / indexing / indexed / failed
    status: str
    error_msg: str
    created_at: SchoolTime
    indexed_at: SchoolTime | None