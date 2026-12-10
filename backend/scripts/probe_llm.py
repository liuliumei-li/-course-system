"""对比:短 prompt 与项目真实长度 prompt 的首字延迟,定位 5.5s 的来源。

用法(backend 目录):python scripts/probe_llm.py
"""

import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

from app.core.config import get_settings

settings = get_settings()
url = f"{settings.llm_base_url.rstrip('/')}/chat/completions"
headers = {"Authorization": f"Bearer {settings.llm_api_key}"}

SHORT = "用两句话解释什么是软件需求。"

# 模拟真实场景：5 块课件内容拼成的上下文，约 2500 字
PARA = (
    "软件开发，从头到尾都建立在一个截然相反的假设之上：需求永不冻结，变化才是常态。"
    "真实的软件系统，其价值不在于能跑，而在于能演进——能响应新需求、能适应新环境、"
    "能在人员流动中继续存活、能在崩溃后自我修复。"
)
LONG = (
    "【资料片段】\n"
    + "\n\n".join(f"[{i}] 第3章-软件需求 第{i + 1}页\n{PARA * 4}" for i in range(1, 6))
    + "\n\n【学生问题】\n我们为什么还要学软件工程"
)


def run(label: str, content: str) -> None:
    payload = {
        "model": settings.llm_model,
        "stream": True,
        "max_tokens": 200,
        "messages": [{"role": "user", "content": content}],
    }
    started = time.perf_counter()
    first = None
    chunks = 0
    pieces: list[str] = []

    with httpx.stream("POST", url, json=payload, headers=headers, timeout=180) as resp:
        for line in resp.iter_lines():
            if not line.startswith("data: "):
                continue
            data = line[6:].strip()
            if data == "[DONE]":
                break
            delta = json.loads(data)["choices"][0]["delta"].get("content")
            if delta:
                chunks += 1
                if first is None:
                    first = time.perf_counter() - started
                pieces.append(delta)

    total = time.perf_counter() - started
    print(
        f"[{label}] prompt {len(content)} 字  首字 {first:.2f}s  "
        f"总耗时 {total:.2f}s  块数 {chunks}  回答 {len(''.join(pieces))} 字"
    )


if __name__ == "__main__":
    run("短 prompt", SHORT)
    run("长 prompt", LONG)
