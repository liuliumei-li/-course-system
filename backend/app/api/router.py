"""API 路由汇总。新增业务模块时，在这里 include。"""

from fastapi import APIRouter

from app.api.routes import (
    analytics,
    assignments,
    auth,
    chat,
    conversations,
    courses,
    documents,
    health,
    learning,
    practice,
    search,
)

api_router = APIRouter()
api_router.include_router(assignments.inbox, prefix="/notifications", tags=["notifications"])
api_router.include_router(assignments.router, prefix="/courses/{course_id}/assignments", tags=["assignments"])
api_router.include_router(learning.router, prefix="/courses/{course_id}/learning", tags=["learning"])
api_router.include_router(practice.router, prefix="/courses/{course_id}/practice", tags=["practice"])

# 系统
api_router.include_router(health.router, tags=["system"])

# 认证：注册 / 登录 / 当前用户（这三个不需要 token）
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])

# 课程：POST/GET /api/courses，POST /api/courses/{id}/documents
api_router.include_router(courses.router, prefix="/courses", tags=["courses"])

# 文档：GET /api/documents/{id}
api_router.include_router(documents.router, prefix="/documents", tags=["documents"])

# 学情监控：GET /api/courses/{id}/analytics（教师专属）
api_router.include_router(analytics.router, prefix="/courses", tags=["analytics"])

# 检索：POST /api/search
api_router.include_router(search.router, prefix="/search", tags=["search"])

# 问答：POST /api/chat
api_router.include_router(chat.router, prefix="/chat", tags=["chat"])

api_router.include_router(conversations.router, prefix="/conversations", tags=["conversations"])
