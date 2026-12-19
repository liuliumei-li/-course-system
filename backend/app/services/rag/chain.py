"""调用大模型生成回答（LangChain LCEL）。"""

from collections.abc import AsyncIterator

from langchain_core.output_parsers import StrOutputParser
from langchain_openai import ChatOpenAI

from app.core.config import get_settings
from app.services.rag.prompt import build_messages

settings = get_settings()


def get_llm(streaming: bool = False) -> ChatOpenAI:
    """DeepSeek 走 OpenAI 兼容协议，所以直接用 ChatOpenAI 换 base_url。"""
    return ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        temperature=settings.llm_temperature,
        max_tokens=settings.llm_max_tokens,
        streaming=streaming,
        timeout=60,
        max_retries=2,
    )


def generate_answer(
    question: str, hits: list[dict], history: list[dict[str, str]] | None = None, mode: str = "qa"
) -> str:
    """非流式：一次性返回全文。"""
    chain = get_llm() | StrOutputParser()
    return chain.invoke(build_messages(question, hits, history, mode))


async def stream_answer(
    question: str, hits: list[dict], history: list[dict[str, str]] | None = None, mode: str = "qa"
) -> AsyncIterator[str]:
    """流式：逐块 yield 文本增量。

    用 astream 而不是 invoke 的好处不只是"看起来快"——
    首字节在 1 秒内就出来了，用户不会盯着空白等 5 秒。
    """
    llm = get_llm(streaming=True)
    async for chunk in llm.astream(build_messages(question, hits, history, mode)):
        if chunk.content:
            yield chunk.content