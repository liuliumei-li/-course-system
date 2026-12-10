import httpx
from fastapi import APIRouter
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import SessionLocal

router = APIRouter(tags=["system"])
settings = get_settings()


def _database_status() -> str:
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return "up"
    except Exception:  # noqa: BLE001  健康检查不抛错，只报告状态
        return "down"


def _ollama_status() -> str:
    try:
        resp = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=2.0)
        return "up" if resp.status_code == 200 else "down"
    except Exception:  # noqa: BLE001
        return "down"


@router.get("/health", summary="健康检查")
def health() -> dict:
    deps = {
        "database": _database_status(),
        "ollama": _ollama_status(),
    }
    return {
        "status": "ok" if deps["database"] == "up" else "degraded",
        "app": settings.app_name,
        "version": settings.version,
        "environment": settings.environment,
        "dependencies": deps,
        # 只暴露"是否配置"，绝不回显密钥本身
        "config": {
            "llm_model": settings.llm_model,
            "llm_configured": bool(settings.llm_api_key),
            "embedding_model": settings.embedding_model,
            "embedding_dim": settings.embedding_dim,
        },
    }
