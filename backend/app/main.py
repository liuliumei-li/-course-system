"""FastAPI 应用入口。

启动：cd backend && .venv\\Scripts\\python -m uvicorn app.main:app --reload --port 8000
文档：http://127.0.0.1:8000/docs
"""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.db.session import init_db
from app.services.indexing import recover_interrupted

logger = logging.getLogger(__name__)

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    # 索引是进程内线程，重启即丢失；把上次残留的中间态标成 failed，
    # 否则前端会一直显示"解析中"，用户没有任何办法处理
    recovered = recover_interrupted()
    if recovered:
        logger.warning("清理了 %d 条被中断的索引任务（状态已置为 failed）", recovered)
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
