"""查询改写：把学生口语问题改写成更适合检索的查询。

为什么需要它：
向量检索懂"意思"，但不一定认得"课件的说法"。
问"哪几类来源"，课件写"外部实体/事物/事件"——语义够近，字面全无重合，
两路都会失手。改写的作用就是把这层"翻译"提前做掉。

代价是每次检索多一次 LLM 调用（约 1 秒），
所以 M5 的评测要同时看"分数涨多少"和"延迟涨多少"。
"""

from langchain_core.output_parsers import StrOutputParser

from app.core.config import get_settings
from app.services.rag.chain import get_llm

settings = get_settings()

REWRITE_SYSTEM = """你是检索查询优化器。把学生的口语化问题改写成更适合检索课程课件的查询。

规则：
1. 补全代词和省略：把"它""这个""那"替换成具体名词；给了历史对话时，用它判断指代。
2. 术语对齐：把口语说法换成课件常见的书面表达（如"咋做"→"如何实现"）。
3. 保留原意：不添加资料里没有的信息，不回答问题，不猜测答案。
4. 问题本身已经明确时，原样返回。
5. 只输出改写后的查询本身：一行，不要引号，不要解释，不要"改写后："之类的前缀。"""


def _history_text(history: list[dict[str, str]] | None) -> str:
    """把最近几轮对话压成一段短文本。

    刻意截断到 100 字：历史只是用来判断"它"指什么，
    带太长反而会把改写引偏，还白烧 token。
    """
    if not history:
        return ""
    turns = settings.rewrite_history_turns
    recent = history[-turns * 2 :] if turns > 0 else []
    lines = []
    for item in recent:
        role = "用户" if item["role"] == "user" else "助手"
        lines.append(f"{role}：{item['content'][:100]}")
    return "\n".join(lines)


def rewrite_query(query: str, history: list[dict[str, str]] | None = None) -> str:
    """返回改写后的查询。

    任何异常都退回原问题——改写是"锦上添花"，
    它挂掉不能让整个问答链路挂掉。
    """
    if not settings.query_rewrite:
        return query

    query = query.strip()
    if len(query) <= 4:          # 太短的问题（"它呢"）改写也无从下手
        return query

    history_block = _history_text(history)
    user_message = (
        f"【历史对话】\n{history_block}\n\n【当前问题】\n{query}"
        if history_block
        else f"【当前问题】\n{query}"
    )

    try:
        chain = get_llm() | StrOutputParser()
        raw = chain.invoke([("system", REWRITE_SYSTEM), ("human", user_message)])
    except Exception:  # noqa: BLE001 —— 改写失败不该影响主流程
        return query

    # 只取第一行，去掉可能的引号与"改写后："前缀
    line = raw.strip().splitlines()[0].strip() if raw.strip() else ""
    for prefix in ("改写后：", "改写：", "查询："):
        if line.startswith(prefix):
            line = line[len(prefix) :].strip()
    line = line.strip("\"'“”")
    # 改写结果为空或长得离谱时，用原问题
    if not line or len(line) > 200:
        return query
    return line