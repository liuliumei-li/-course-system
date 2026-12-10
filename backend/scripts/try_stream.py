"""验收 SSE 流式输出：打印首字延迟、事件顺序、总耗时。

用法（backend 目录）：
    python scripts/try_stream.py "问题" [course_id] [conversation_id]
"""

import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

URL = "http://127.0.0.1:8000/api/chat/stream"


def main() -> None:
    question = sys.argv[1] if len(sys.argv) > 1 else "我们为什么还要学软件工程"
    course_id = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    conversation_id = int(sys.argv[3]) if len(sys.argv) > 3 else None

    payload = {"query": question, "course_id": course_id}
    if conversation_id is not None:
        payload["conversation_id"] = conversation_id

    started = time.perf_counter()
    first_token_at = None
    event = ""
    collected: list[str] = []
    delta_count = 0

    with httpx.stream("POST", URL, json=payload, timeout=180) as resp:
        print(f"HTTP {resp.status_code}")
        for line in resp.iter_lines():
            if not line:
                continue
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                if event == "sources":
                    print("sources:", [(s["doc_name"], s["page_no"], s["score"]) for s in data["sources"]])
                elif event == "delta":
                    if first_token_at is None:
                        first_token_at = time.perf_counter() - started
                    delta_count += 1
                    collected.append(data["text"])
                    print(data["text"], end="", flush=True)
                elif event == "done":
                    print()
                    print(f"done: message_id={data['message_id']} latency={data['latency_ms']}ms refused={data['refused']}")

    answer = "".join(collected)
    print("-" * 60)
    print(f"首字延迟: {first_token_at:.2f}s")
    print(f"总耗时  : {time.perf_counter() - started:.2f}s")
    print(f"delta 数: {delta_count}")
    print(f"字数    : {len(answer)}")


if __name__ == "__main__":
    main()