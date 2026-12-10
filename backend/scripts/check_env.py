"""环境自检：数据库 / Ollama Embedding / DeepSeek 对话。

用法（在 backend 目录下）：
    python scripts/check_env.py

任何一项失败都会打印原因并以非 0 退出，方便在写业务代码前先排除外部依赖问题。
"""

import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import SessionLocal, init_db

settings = get_settings()
ok = True


def report(name: str, passed: bool, detail: str = "") -> None:
    global ok
    ok = ok and passed
    mark = "PASS" if passed else "FAIL"
    print(f"[{mark}] {name}" + (f"  {detail}" if detail else ""))


def check_database() -> None:
    try:
        init_db()
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        report("关系库", True, settings.database_url)
    except Exception as exc:  # noqa: BLE001
        report("关系库", False, f"{type(exc).__name__}: {exc}")


def check_embedding() -> None:
    url = f"{settings.ollama_base_url}/api/embed"
    payload = {"model": settings.embedding_model, "input": ["监督学习是一种机器学习方法"]}
    try:
        started = time.perf_counter()
        resp = httpx.post(url, json=payload, timeout=60.0)
        elapsed = time.perf_counter() - started
        if resp.status_code != 200:
            report("Ollama Embedding", False, f"HTTP {resp.status_code}: {resp.text[:200]}")
            return
        vectors = resp.json().get("embeddings") or []
        if not vectors:
            report("Ollama Embedding", False, "返回里没有 embeddings 字段")
            return
        dim = len(vectors[0])
        norm = sum(v * v for v in vectors[0]) ** 0.5
        passed = dim == settings.embedding_dim
        hint = "" if passed else f"（配置 EMBEDDING_DIM={settings.embedding_dim} 与实际不符，请改配置）"
        report(
            "Ollama Embedding",
            passed,
            f"{settings.embedding_model} dim={dim} norm={norm:.3f} 耗时={elapsed * 1000:.0f}ms{hint}",
        )
    except Exception as exc:  # noqa: BLE001
        report("Ollama Embedding", False, f"{type(exc).__name__}: {exc}（Ollama 起了吗？ollama serve）")


def check_llm() -> None:
    if not settings.llm_api_key:
        report("DeepSeek 对话", False, "LLM_API_KEY 为空，请在 backend/.env 填写")
        return
    url = f"{settings.llm_base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": settings.llm_model,
        "messages": [{"role": "user", "content": "只回复两个字：你好"}],
        "max_tokens": 16,
        "temperature": 0,
    }
    headers = {"Authorization": f"Bearer {settings.llm_api_key}"}
    try:
        started = time.perf_counter()
        resp = httpx.post(url, json=payload, headers=headers, timeout=60.0)
        elapsed = time.perf_counter() - started
        if resp.status_code != 200:
            report("DeepSeek 对话", False, f"HTTP {resp.status_code}: {resp.text[:200]}")
            return
        content = resp.json()["choices"][0]["message"]["content"].strip()
        usage = resp.json().get("usage", {})
        report(
            "DeepSeek 对话",
            True,
            f"model={settings.llm_model} 回复={content!r} tokens={usage.get('total_tokens')} 耗时={elapsed * 1000:.0f}ms",
        )
    except Exception as exc:  # noqa: BLE001
        report("DeepSeek 对话", False, f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    print(f"配置来源: backend/.env  |  环境: {settings.environment}")
    check_database()
    check_embedding()
    check_llm()
    print("-" * 60)
    print("全部通过，可以开始 M1。" if ok else "有失败项，先按上面提示修好再往下走。")
    sys.exit(0 if ok else 1)
