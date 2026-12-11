"""按页切块：绝不跨页，保证页码可精确引用。

设计依据（实测）：本课程课件平均 232 字/页，chunk_size=500 时绝大多数页
只产生 1 块，粒度实际就是"一页"。这是好事——幻灯片本身就是语义单元。
"""

import sys
from collections import Counter
from dataclasses import dataclass

from app.services.parsing.pdf import TextPage

# 低于这个字数的页视为封面/过渡页，不进索引（它们对检索只有污染）
MIN_PAGE_CHARS = 20


@dataclass
class Chunk:
    page_no: int
    chunk_index: int
    text: str
    location_type: str = "page"     # page | time
    location_value: int = 0         # 页码 或 起始秒数


def split_page_text(text: str, size: int, overlap: int) -> list[str]:
    """页内切块。绝大多数页返回 1 条。"""
    overlap = min(overlap, size // 2)          # 防止 overlap >= size 造成死循环
    paras = [p.strip() for p in text.splitlines() if p.strip()]

    chunks: list[str] = []
    buf = ""
    for para in paras:
        while len(para) > size:                # 超长段落（如整页表格）硬切
            chunks.append(para[:size])
            para = para[size - overlap:]
        if not buf:
            buf = para
        elif len(buf) + 1 + len(para) <= size:
            buf = f"{buf}\n{para}"
        else:
            chunks.append(buf)
            buf = (buf[-overlap:] + "\n" + para) if overlap else para
    if buf:
        chunks.append(buf)
    return chunks


def chunk_document(
    pages: list[TextPage], size: int = 500, overlap: int = 80
) -> tuple[list[Chunk], list[int]]:
    """返回 (块列表, 被跳过的页码列表)。"""
    chunks: list[Chunk] = []
    skipped: list[int] = []
    index = 0

    for page in pages:
        text = page.text.strip()
        if len(text) < MIN_PAGE_CHARS:
            skipped.append(page.page_no)
            continue
        for piece in split_page_text(text, size, overlap):
            chunks.append(Chunk(page_no=page.page_no, chunk_index=index, text=piece, location_type="page", location_value=page.page_no))
            index += 1

    return chunks, skipped


def chunk_time_segments(
    segments: list, window_seconds: int = 45, max_chars: int = 500
) -> list[Chunk]:
    """把带时间戳的转写段落合并成"时间窗"知识块。

    视频没有"页"，能定位的最小单位是时间。切分策略：
      - 连续累积段落，直到时长接近 window_seconds 或字数接近 max_chars
      - 每个块的 location_value = 该窗口**起始秒数**，点击引用时从这一秒开始播

    为什么按时间窗而不是一句一块：
    一句话平均十几字，太碎，检索时上下文不足；45 秒通常能覆盖一个完整知识点。
    """
    chunks: list[Chunk] = []
    index = 0

    buffer: list[str] = []
    window_start: float | None = None
    buffer_chars = 0

    for seg in segments:
        if window_start is None:
            window_start = seg.start

        buffer.append(seg.text)
        buffer_chars += len(seg.text)

        span = seg.end - window_start
        if span >= window_seconds or buffer_chars >= max_chars:
            chunks.append(
                Chunk(
                    page_no=0,  # 视频没有页码，这个字段留 0 仅供兼容
                    chunk_index=index,
                    text="".join(buffer),
                    location_type="time",
                    location_value=int(window_start),
                )
            )
            index += 1
            buffer = []
            buffer_chars = 0
            window_start = None

    # 收尾：剩下的不足一个窗口也要成块，否则最后几十秒会丢
    if buffer and window_start is not None:
        chunks.append(
            Chunk(
                page_no=0,
                chunk_index=index,
                text="".join(buffer),
                location_type="time",
                location_value=int(window_start),
            )
        )

    return chunks


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from pathlib import Path

    from app.services.parsing.pdf import parse_pdf

    path = sys.argv[1]
    chunks, skipped = chunk_document(parse_pdf(path))

    print(f"文档: {Path(path).name}")
    print(f"总块数: {len(chunks)}")
    print(f"平均字数: {sum(len(c.text) for c in chunks) / len(chunks):.0f}")
    print(f"跳过的页: {skipped}")

    per_page = Counter(c.page_no for c in chunks)
    print(f"每页块数分布: {dict(Counter(per_page.values()))}")

    print(f"\n===== 第 1 块（第 {chunks[0].page_no} 页）=====")
    print(chunks[0].text)