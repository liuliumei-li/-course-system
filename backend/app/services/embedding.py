"""Ollama 批量向量化（qwen3-embedding:0.6b，1024 维）。"""

import httpx

from app.core.config import get_settings

settings = get_settings()


class EmbeddingError(RuntimeError):
    """向量化失败，便于上层把文档标记为 failed。"""


def embed_texts(texts: list[str], timeout: float = 180.0) -> list[list[float]]:
    if not texts:
        return []

    resp = httpx.post(
        f"{settings.ollama_base_url}/api/embed",
        json={
            "model": settings.embedding_model,
            "input": texts,
            "keep_alive": settings.embedding_keep_alive,  # 防止空闲卸载
        },
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise EmbeddingError(f"Ollama 返回 {resp.status_code}: {resp.text[:200]}")

    vectors = resp.json().get("embeddings") or []
    if len(vectors) != len(texts):
        raise EmbeddingError(f"返回 {len(vectors)} 条向量，应为 {len(texts)} 条")
    for vector in vectors:
        if len(vector) != settings.embedding_dim:
            raise EmbeddingError(
                f"维度 {len(vector)} 与配置 EMBEDDING_DIM={settings.embedding_dim} 不一致"
            )
    return vectors


def embed_in_batches(texts: list[str], batch_size: int | None = None) -> list[list[float]]:
    """按批调用，避免一次塞太多导致超时。"""
    size = batch_size or settings.embedding_batch_size
    out: list[list[float]] = []
    for start in range(0, len(texts), size):
        out.extend(embed_texts(texts[start : start + size]))
    return out