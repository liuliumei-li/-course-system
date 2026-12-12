"""交叉编码器重排（rerank）。

为什么需要：混合检索的召回已经到 96.6%（@5），但 @1 只有 75.9%——
答案基本都在候选里，只是没排到第一位。向量检索是"分别编码再算距离"的双塔结构，
问题和片段之间没有交互；交叉编码器把 (问题, 片段) 拼在一起过一遍模型，
能捕捉"这段到底在不在回答问题"。

选型：
- 模型 BAAI/bge-reranker-base 的 ONNX int8 量化版（约 266MB）
- 用 onnxruntime + tokenizers 推理，**不装 torch**（torch 要 2.5GB，这里用不上）
- CPU 上 20 个候选约几百毫秒，只在检索链路尾部加一次

输出是 sigmoid 后的 0–1 分，和余弦分不是一回事：
余弦分用于"拒答阈值"，rerank 分只用于"排序"。两者刻意分开，
否则阈值又得重新校准一遍。
"""

import glob
import os
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from app.core.config import get_settings

settings = get_settings()

# HuggingFace 上的 ONNX 版本（transformers.js 生态，权重已导出好，省去转换）
REPO_ID = "Xenova/bge-reranker-base"
FILES = ("onnx/model_int8.onnx", "tokenizer.json")

_tokenizer: Tokenizer | None = None
_session: ort.InferenceSession | None = None
_loaded = False
_load_error: str = ""


def _model_dir() -> Path | None:
    """在 HF 缓存里找到下载后的快照目录。"""
    pattern = str(settings.models_dir / "models--Xenova--bge-reranker-base" / "snapshots" / "*")
    hits = glob.glob(pattern)
    if not hits:
        return None
    # 取最新的那个快照（正常情况下只有一个）
    return Path(sorted(hits)[-1])


def _ensure_downloaded() -> Path | None:
    """模型不在本地就下载。首次会拉 266MB，之后走缓存。"""
    snapshot = _model_dir()
    if snapshot is not None and (snapshot / "onnx" / "model_int8.onnx").exists():
        return snapshot

    try:
        from huggingface_hub import hf_hub_download

        for filename in FILES:
            hf_hub_download(REPO_ID, filename, cache_dir=str(settings.models_dir))
    except Exception as exc:  # noqa: BLE001 —— 下载失败要能降级，不能拖垮问答
        global _load_error
        _load_error = f"{type(exc).__name__}: {exc}"
        return None
    return _model_dir()


def is_available() -> bool:
    """懒加载并返回是否可用。首次调用会下载模型。"""
    global _tokenizer, _session, _loaded

    if _loaded:
        return _session is not None
    _loaded = True

    snapshot = _ensure_downloaded()
    if snapshot is None:
        return False

    try:
        tokenizer = Tokenizer.from_file(str(snapshot / "tokenizer.json"))
        # 512 是 bge-reranker 的训练长度；超长截断即可，课件单块只有几百字
        tokenizer.enable_truncation(max_length=512)
        tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

        session = ort.InferenceSession(
            str(snapshot / "onnx" / "model_int8.onnx"),
            providers=["CPUExecutionProvider"],
        )
    except Exception as exc:  # noqa: BLE001
        global _load_error
        _load_error = f"{type(exc).__name__}: {exc}"
        return False

    _tokenizer, _session = tokenizer, session
    return True


def last_error() -> str:
    return _load_error


def score_pairs(pairs: list[tuple[str, str]]) -> list[float]:
    """给若干 (问题, 片段) 打分，返回 0–1 的相关性。

    没有模型时返回空列表，调用方据此跳过重排。
    """
    if not pairs or not is_available():
        return []
    assert _tokenizer is not None and _session is not None

    # 必须用 encode_batch：单个 encode 不会 padding，拼不成矩形张量
    encodings = _tokenizer.encode_batch(list(pairs))
    ids = np.array([e.ids for e in encodings], dtype=np.int64)
    mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)

    logits = _session.run(None, {"input_ids": ids, "attention_mask": mask})[0]
    flat = np.asarray(logits).reshape(-1)
    return [float(x) for x in 1.0 / (1.0 + np.exp(-flat))]


def rerank(query: str, hits: list[dict], top_k: int) -> list[dict]:
    """按交叉编码器分数重排，返回前 top_k 条。

    每条命中会多两个字段：
      rerank_score：重排分（排序依据）
      pool_best   ：**重排前**候选池里的最高余弦分
                    —— 拒答阈值是基于余弦校准的，必须保留原值，
                       否则重排把高分候选挤出去后，拒答行为会莫名改变。
    """
    if not hits:
        return hits

    scores = score_pairs([(query, h.get("text", "")) for h in hits])
    if not scores:
        return hits[:top_k]

    pool_best = max(float(h.get("score", 0.0)) for h in hits)
    for hit, s in zip(hits, scores):
        hit["rerank_score"] = s
        hit["pool_best"] = pool_best

    ranked = sorted(hits, key=lambda h: h["rerank_score"], reverse=True)
    return ranked[:top_k]
