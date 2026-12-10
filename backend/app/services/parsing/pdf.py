"""PDF → 带页码的干净文本。

页码是后续"出处引用"的唯一依据，务必 1-based（第 1 页 = 第 1 张纸）。
"""

import sys
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from app.services.parsing.clean import merge_lines


@dataclass
class TextPage:
    page_no: int  # 从 1 开始，对应"第几张纸"
    text: str


def parse_pdf(path: str | Path) -> list[TextPage]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"找不到文件：{path}")

    pages: list[TextPage] = []
    with pymupdf.open(path) as doc:
        for offset, page in enumerate(doc):
            raw = page.get_text("text")
            pages.append(TextPage(page_no=offset + 1, text=merge_lines(raw)))
    return pages


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    pages = parse_pdf(sys.argv[1])
    total = sum(len(p.text) for p in pages)
    print(f"页数: {len(pages)}")
    print(f"总字符: {total}")
    for p in pages[:3]:
        seg_count = len([seg for seg in p.text.splitlines() if seg.strip()])
        print(f"\n===== 第 {p.page_no} 页（{len(p.text)} 字符 / {seg_count} 段）=====")
        print(p.text[:400])