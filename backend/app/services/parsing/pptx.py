"""PPTX → 页级文本。

一张幻灯片 = 一页。这个映射非常自然，所以 PPT 的页码引用天然准确：
引用「第 5 页」就是第 5 张幻灯片，转成 PDF 后翻到第 5 页也是同一张。

要抽的内容有三类，缺一类都会丢信息：
  1. 文本框（标题、正文、要点）
  2. 表格（很多课件把对比放进表格，只取文本框会全丢）
  3. 备注（老师常把讲解写在备注里，那才是最有价值的部分）
"""

from pathlib import Path

import pptx

from app.services.parsing.pdf import TextPage


def parse_pptx(path: str | Path) -> list[TextPage]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"找不到文件：{path}")

    prs = pptx.Presentation(str(path))
    pages: list[TextPage] = []

    for index, slide in enumerate(prs.slides, start=1):
        blocks: list[str] = []

        for shape in slide.shapes:
            # 文本框：标题、正文、项目符号都在这里
            if shape.has_text_frame:
                text = shape.text_frame.text.strip()
                if text:
                    blocks.append(text)

            # 表格：按行拼成 "a | b | c"，保留列结构比整块拍平更好读
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    if any(cells):
                        blocks.append(" | ".join(cells))

        # 备注页：讲解、例题、补充说明常放这里
        if slide.has_notes_slide:
            note = slide.notes_slide.notes_text_frame.text.strip()
            if note:
                blocks.append(note)

        pages.append(TextPage(page_no=index, text="\n".join(blocks)))

    return pages
