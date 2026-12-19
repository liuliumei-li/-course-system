"""检索接口的请求/响应模型。"""

from typing import Literal
from pydantic import BaseModel, Field, ConfigDict


class SearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    mode: Literal["keyword", "vector", "hybrid"] = "hybrid"
    document_ids: list[int] | None = Field(default=None, min_length=1, max_length=100)
    media: Literal["pdf", "pptx", "docx", "video"] | None = None
    query: str = Field(min_length=1, max_length=200, description="用户问题，1–200 字")
    course_id: int = Field(description="限定在某门课程内检索")
    # 非空表示只在这一份课件里检索（"本课件检索"）；空表示整个课程
    document_id: int | None = Field(default=None, description="限定在某一份课件内")
    # le=20 是保护：一次返回太多片段，前端渲染不动，向量库也白算
    top_k: int = Field(default=5, ge=1, le=20, description="返回条数，1–20")


class SearchHit(BaseModel):
    bm25: float | None = None
    rerank_score: float | None = None
    rrf: float | None = None
    chunk_id: str      # 形如 "1:12"，即 文档id:块序号
    doc_name: str      # 《第3章-软件需求》 里的书名号内部分
    page_no: int       # 老字段，保留兼容
    # 位置：page（页码）或 time（视频起始秒数）
    location_type: str = "page"
    location_value: int = 0
    score: float       # 余弦相似度，越大越相关
    text: str          # 片段原文（带出处前缀，便于直接展示）


class SearchResponse(BaseModel):
    terms: list[str] = []
    elapsed_ms: int = 0
    query: str
    course_id: int
    total: int                       # 实际命中条数（可能少于 top_k）
    hits: list[SearchHit]
    # 本次检索限定的课件 id（整体检索为 None），前端据此显示"仅在本课件内"
    document_id: int | None = None