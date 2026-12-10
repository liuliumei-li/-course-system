"""把 PDF 提取出的"版面行"合并成语义段落。

PDF 只告诉我们"这一行字在页面的这个位置"，不告诉我们"这是不是一段"。
中文课件里一个段落常被排版拆成 3–5 行，必须按标点合并回来，
否则切块时一句完整的话会被切成互相没有上下文的碎片。
"""

import re

# 句子结束符：出现在行尾，说明这一段话讲完了
SENTENCE_END = tuple("。！？；!?;:")

# 项目符号 / 编号开头：说明这是新的一条，不要往上合并
BULLET_START = re.compile(
    r"^\s*("
    r"\d+\s*[）).、]"          # 1)  2.  3、
    r"|[（(]\s*\d+\s*[）)]"     # (1) （2）
    r"|[①②③④⑤⑥⑦⑧⑨⑩]"
    r"|[•·▪◦-]\s"            # • - ·
    r"|[一二三四五六七八九十]+\s*、"
    r")"
)


def merge_lines(text: str) -> str:
    """把一行行版面文本合并成段落，返回以 \\n 分隔的段落串。"""
    lines = [ln.strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln]          # 丢掉空行

    paragraphs: list[str] = []
    for line in lines:
        if not paragraphs:
            paragraphs.append(line)
            continue

        prev = paragraphs[-1]
        starts_new = (
            BULLET_START.match(line) is not None      # 新条目
            or prev.endswith(SENTENCE_END)            # 上一段已收尾
            or len(prev) <= 12                        # 上一行像小标题
        )
        if starts_new:
            paragraphs.append(line)
        else:
            paragraphs[-1] = prev + line              # 中文不加空格，直接接上

    return "\n".join(paragraphs)