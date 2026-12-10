"""检索接口的请求/响应模型。"""

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200, description="用户问题，1–200 字")
    course_id: int = Field(description="限定在某门课程内检索")
    # le=20 是保护：一次返回太多片段，前端渲染不动，向量库也白算
    top_k: int = Field(default=5, ge=1, le=20, description="返回条数，1–20")


class SearchHit(BaseModel):
    chunk_id: str      # 形如 "1:12"，即 文档id:块序号
    doc_name: str      # 《第3章-软件需求》 里的书名号内部分
    page_no: int       # 出处页码，前端点它跳 PDF 对应页
    score: float       # 余弦相似度，越大越相关
    text: str          # 片段原文（带出处前缀，便于直接展示）


class SearchResponse(BaseModel):
    query: str
    course_id: int
    total: int                       # 实际命中条数（可能少于 top_k）
    hits: list[SearchHit]