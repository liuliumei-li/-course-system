"""文档出参。status 是前端轮询的唯一依据。"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    course_id: int
    filename: str
    file_type: str
    page_count: int
    chunk_count: int
    # pending / parsing / indexing / indexed / failed
    status: str
    error_msg: str
    created_at: datetime
    indexed_at: datetime | None