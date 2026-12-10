"""测 LangChain 的 astream 首字延迟，与裸 httpx 对比。"""

import asyncio
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.rag.chain import get_llm

MESSAGES = [("human", "用两句话解释什么是软件需求。")]


async def main() -> None:
    llm = get_llm(streaming=True)
    started = time.perf_counter()
    first = None
    chunks = 0
    pieces: list[str] = []

    async for chunk in llm.astream(MESSAGES):
        if chunk.content:
            chunks += 1
            if first is None:
                first = time.perf_counter() - started
            pieces.append(chunk.content)

    total = time.perf_counter() - started
    print(
        f"LangChain astream: 首字 {first:.2f}s  总耗时 {total:.2f}s  "
        f"块数 {chunks}  字数 {len(''.join(pieces))}"
    )


if __name__ == "__main__":
    asyncio.run(main())
