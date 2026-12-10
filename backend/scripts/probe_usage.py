"""验证 DeepSeek 是否因为 stream_options.include_usage 而缓冲整个响应。"""

import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

from app.core.config import get_settings

settings = get_settings()
URL = f"{settings.llm_base_url.rstrip('/')}/chat/completions"
HEADERS = {"Authorization": f"Bearer {settings.llm_api_key}"}
BASE = {
    "model": settings.llm_model,
    "stream": True,
    "max_tokens": 200,
    "messages": [{"role": "user", "content": "用两句话解释什么是软件需求。"}],
}


def probe(label: str, extra: dict) -> None:
    payload = {**BASE, **extra}
    started = time.perf_counter()
    first = None
    chunks = 0
    pieces: list[str] = []

    with httpx.stream("POST", URL, json=payload, headers=HEADERS, timeout=180) as resp:
        for line in resp.iter_lines():
            if not line.startswith("data: "):
                continue
            data = line[6:].strip()
            if data == "[DONE]":
                break
            content = json.loads(data)["choices"][0]["delta"].get("content")
            if content:
                chunks += 1
                if first is None:
                    first = time.perf_counter() - started
                pieces.append(content)

    print(
        f"{label}: 首字 {first:.2f}s  总耗时 {time.perf_counter() - started:.2f}s  "
        f"块数 {chunks}  字数 {len(''.join(pieces))}"
    )


if __name__ == "__main__":
    probe("不带 usage     ", {})
    probe("带 include_usage", {"stream_options": {"include_usage": True}})
