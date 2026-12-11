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

    # ---- 检索模式 ----
    # vector：只用向量；hybrid：向量 + BM25 混合（推荐）
    retrieval_mode: str = "hybrid"
    # 每一路各取多少个候选交给 RRF 融合，最后再截到 top_k
    hybrid_candidates: int = 20
    # RRF 的经验常数：越大，名次之间的差距越平缓
    rrf_k: int = 60
    # 两路在融合时的权重。中文课件页短、常用词多，BM25 噪声大，
    # 所以给它降权到 0.1；这个值由 scripts/tune_rrf.py 在本套课件上扫出来的
    rrf_vector_weight: float = 1.0
    rrf_bm25_weight: float = 0.1

    # ---- 查询改写 ----
    # 实测：盲改写零收益且损害拒答（详见 README「尝试与取舍」），默认关闭。
    # 保留代码与开关，便于在课程术语表就绪后重新实验
    query_rewrite: bool = False
    # 改写时带几条历史消息，用于补全"它""这个"这类指代；0 表示不带
    rewrite_history_turns: int = 2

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
