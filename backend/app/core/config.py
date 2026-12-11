"""全局配置。

所有可变项都走环境变量 / .env，禁止在代码里硬编码密钥与路径。
新增配置项时，同步更新 backend/.env.example。
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ 目录，用于把相对路径锚定到项目内，避免受启动目录影响
BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---- 应用 ----
    app_name: str = "course-system"
    version: str = "0.1.0"
    environment: str = "dev"
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # ---- 存储 ----
    storage_dir: Path = BACKEND_DIR / "storage"
    upload_dir: Path = BACKEND_DIR / "storage" / "uploads"
    # 向量数据落在 storage/vectors.npz + vectors_meta.json，由 vector_store.py 直接管理
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'storage' / 'course_system.db').as_posix()}"

    # ---- LLM（DeepSeek，OpenAI 兼容协议）----
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_model: str = "deepseek-chat"
    llm_temperature: float = 0.2
    llm_max_tokens: int = 1024

    # ---- Embedding（本机 Ollama）----
    ollama_base_url: str = "http://127.0.0.1:11434"
    embedding_model: str = "qwen3-embedding:0.6b"
    embedding_dim: int = 1024  # 换模型必须同步改这里并重建索引
    embedding_batch_size: int = 16
    embedding_keep_alive: str = "24h"

    # ---- 检索 / 切块 ----
    chunk_size: int = 500
    chunk_overlap: int = 80
    retrieve_top_k: int = 10
    context_top_k: int = 5
    min_relevance_score: float = 0.35

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def ensure_dirs(self) -> None:
        """确保运行所需的目录存在（首次启动时调用）。"""
        for path in (self.storage_dir, self.upload_dir):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
