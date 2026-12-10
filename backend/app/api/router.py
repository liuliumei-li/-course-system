"""API 路由汇总。新增业务模块时，在这里 include。"""

from fastapi import APIRouter

from app.api.routes import chat, courses, documents, health, search, conversations

api_router = APIRouter()

# 系统
api_router.include_router(health.router, tags=["system"])

# 课程：POST/GET /api/courses，POST /api/courses/{id}/documents
api_router.include_router(courses.router, prefix="/courses", tags=["courses"])

# 文档：GET /api/documents/{id}
api_router.include_router(documents.router, prefix="/documents", tags=["documents"])

# 检索：POST /api/search
api_router.include_router(search.router, prefix="/search", tags=["search"])

# 问答：POST /api/chat
api_router.include_router(chat.router, prefix="/chat", tags=["chat"])

api_router.include_router(conversations.router, prefix="/conversations", tags=["conversations"])