"""最小向量库：numpy 暴力余弦检索 + 落盘。

为什么不直接用 Chroma：本机安全策略拒绝 chromadb 的 Rust SQLite 后端打开数据库
（sqlx code 14），与代码无关。chunk 规模在千级时，暴力检索足够快且完全可解释。

对外接口与原先的 Chroma 版完全一致：count / upsert_chunks / delete_document / query。
将来若要换回 Chroma 或换 FAISS，只改本文件，调用方不动。
"""

import json
import threading
from pathlib import Path
from typing import Any

import numpy as np

from app.core.config import get_settings

settings = get_settings()

VECTORS_PATH = settings.storage_dir / "vectors.npz"
META_PATH = settings.storage_dir / "vectors_meta.json"

_lock = threading.Lock()

# 进程内缓存。(向量矩阵, 元数据列表)，None 表示还没加载过。
#
# 为什么需要：原来每次 query 都要 np.load 解压 npz + 读 JSON，
# 相当于**每次提问都做一次磁盘 I/O**。百级 chunk 时只是慢几毫秒，
# 但这个结构是 O(数据量) 的，数据一多会先崩在这里而不是向量计算。
_cache: tuple[np.ndarray, list[dict[str, Any]]] | None = None


def _empty() -> np.ndarray:
    return np.zeros((0, settings.embedding_dim), dtype=np.float32)


def _normalize(matrix: np.ndarray) -> np.ndarray:
    """L2 归一化后，内积即余弦相似度。"""
    if matrix.size == 0:
        return matrix
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


def _load() -> tuple[np.ndarray, list[dict[str, Any]]]:
    if not VECTORS_PATH.exists() or not META_PATH.exists():
        return _empty(), []
    vectors = np.load(VECTORS_PATH)["vectors"].astype(np.float32)
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    return vectors, meta


def _load_cached() -> tuple[np.ndarray, list[dict[str, Any]]]:
    """读缓存，没有才真正读盘。所有读路径都走这里。"""
    global _cache
    if _cache is None:
        _cache = _load()
    return _cache


def _save(vectors: np.ndarray, meta: list[dict[str, Any]]) -> None:
    global _cache
    VECTORS_PATH.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(VECTORS_PATH, vectors=vectors)
    META_PATH.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    # 写完立刻更新缓存，下次查询直接命中，不用再读盘
    _cache = (vectors.astype(np.float32), meta)


def reload() -> None:
    """强制丢弃缓存、下次读盘。

    只有在**进程外**改动了向量文件（比如手工跑迁移脚本）后才需要调用；
    正常的增删都经过 _save，缓存会自动更新。
    """
    global _cache
    _cache = None


def count() -> int:
    vectors, _ = _load_cached()
    return int(vectors.shape[0])


def upsert_chunks(document_id: int, items: list[dict[str, Any]]) -> None:
    """先删该文档的旧向量，再整批写入——保证重复索引幂等。"""
    if not items:
        return
    new_vectors = np.asarray([it["embedding"] for it in items], dtype=np.float32)
    if new_vectors.shape[1] != settings.embedding_dim:
        raise ValueError(
            f"向量维度 {new_vectors.shape[1]} 与 EMBEDDING_DIM={settings.embedding_dim} 不一致"
        )

    with _lock:
        vectors, meta = _load_cached()
        keep = [i for i, m in enumerate(meta) if m.get("document_id") != int(document_id)]
        base = vectors[keep] if len(keep) else _empty()
        merged_vectors = np.vstack([base, _normalize(new_vectors)])
        merged_meta = [meta[i] for i in keep] + [
            {
                "chunk_id": f"{document_id}:{it['chunk_index']}",
                "document_id": int(document_id),
                "course_id": int(it["course_id"]),
                "page_no": int(it["page_no"]),
                "location_type": str(it.get("location_type", "page")),
                "location_value": int(it.get("location_value", it["page_no"])),
                "chunk_index": int(it["chunk_index"]),
                "doc_name": str(it["doc_name"]),
                "text": it["text"],
            }
            for it in items
        ]
        _save(merged_vectors, merged_meta)


def delete_document(document_id: int) -> int:
    with _lock:
        vectors, meta = _load_cached()
        keep = [i for i, m in enumerate(meta) if m.get("document_id") != int(document_id)]
        removed = len(meta) - len(keep)
        if removed:
            _save(vectors[keep] if keep else _empty(), [meta[i] for i in keep])
        return removed


def query(
    query_embedding: list[float],
    course_id: int,
    top_k: int = 5,
    document_id: int | set[int] | None = None,
) -> list[dict[str, Any]]:
    """向量检索。

    document_id 非空时只在这一份课件里找（"本课件检索"）。
    过滤放在**打分之前**（构建 allowed 掩码），而不是取完 top_k 再筛——
    否则可能筛完只剩 1 条，明明库里还有别的相关块。
    """
    vectors, meta = _load_cached()
    if not meta:
        return []

    q = _normalize(np.asarray(query_embedding, dtype=np.float32).reshape(1, -1))[0]
    ids = document_id if isinstance(document_id, set) else {document_id}
    scores = vectors @ q  # 都已归一化，内积 = 余弦相似度

    allowed = np.array(
        [
            m["course_id"] == int(course_id)
            and (document_id is None or int(m.get("document_id", -1)) in ids)
            for m in meta
        ]
    )
    if not allowed.any():
        return []

    scores = np.where(allowed, scores, -1.0)
    top_indices = np.argsort(-scores)[:top_k]

    return [
        {
            "chunk_id": meta[i]["chunk_id"],
            "text": meta[i]["text"],
            "doc_name": meta[i]["doc_name"],
            "page_no": meta[i].get("page_no", 0),
            # 位置抽象：老元数据没有这两个字段时按 page 兜底
            "location_type": meta[i].get("location_type", "page"),
            "location_value": int(
                meta[i].get("location_value", meta[i].get("page_no", 0))
            ),
            "score": float(scores[i]),
        }
        for i in top_indices
        if scores[i] > -1.0
    ]