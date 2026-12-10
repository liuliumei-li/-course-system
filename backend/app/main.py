"""FastAPI 应用入口。

启动：cd backend && .venv\\Scripts\\python -m uvicorn app.main:app --reload --port 8000
文档：http://127.0.0.1:8000/docs
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.db.session import init_db

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()  # M0：建表 + 建目录；M1 改为 Alembic 迁移
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="课程学习智能问答与知识检索系统",
        version=settings.version,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
