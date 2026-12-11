"""全局配置。

所有可变项都走环境变量 / .env，禁止在代码里硬编码密钥与路径。
新增配置项时，同步更新 backend/.env.example。
"""

from functools import lru_cache
import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ 目录，用于把相对路径锚定到项目内，避免受启动目录影响
BACKEND_DIR = Path(__file__).resolve().parents[2]

# HuggingFace 的模型缓存默认在 %USERPROFILE%\.cache\huggingface，
# 而本机对用户目录的写入受限（建目录会被拒），下载必然失败。
# 这里在**任何 huggingface_hub 导入之前**改到项目内——
# 所以 asr.py 必须先 import 本模块，再 import faster_whisper。
os.environ.setdefault("HF_HOME", str(BACKEND_DIR / "storage" / "models"))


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

    # ---- 视频转写（ASR）----
    # faster-whisper 的模型名：tiny / base / small / medium / large-v3
    # small 在 CPU 上约 15–25 秒/分钟音频，中文准确度够用
    asr_model: str = "small"
    asr_device: str = "cpu"
    asr_compute_type: str = "int8"   # CPU 上 int8 比 float32 快 2–3 倍
    # 转写结果按多少秒合并成一个知识块。太小则语义碎片化，太大则定位不准
    video_chunk_seconds: int = 45
    # 模型下载目录（HF_HOME），放在项目内避免用户目录写入限制
    models_dir: Path = BACKEND_DIR / "storage" / "models"
    # 模型下载源。官方 huggingface.co 在国内经常只有几 KB/s，
    # 默认走镜像；想用官方源就把它设成空字符串。
    hf_endpoint: str = "https://hf-mirror.com"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def ensure_dirs(self) -> None:
        """确保运行所需的目录存在（首次启动时调用）。"""
        for path in (self.storage_dir, self.upload_dir, self.models_dir):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()


# 把镜像地址写进环境变量：huggingface_hub 在导入时读 HF_ENDPOINT，
# 所以必须在它导入之前设置（asr.py 恰好是先 import config 再 import faster_whisper）。
# 用 setdefault 是为了不覆盖用户自己在系统里设的值。
if _endpoint := get_settings().hf_endpoint:
    os.environ.setdefault("HF_ENDPOINT", _endpoint)

# 关掉 huggingface 的新传输协议（xet）：实测它在本机会一直卡在几 MB，
# 换成传统 HTTP 下载后速度正常。只影响下载，不影响模型推理。
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
