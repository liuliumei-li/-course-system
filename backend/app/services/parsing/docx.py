"""DOCX → 页级文本。

Word 文档没有"页"这个概念（分页是渲染时才决定的），所以两条路：

  A. 转成 PDF，再用 pymupdf 按页取文本 —— 页码是真的，与预览对得上
  B. 用 python-docx 按段落切，页码只能靠估算 —— 页码是假的

这里选 A，并且**明确要求安装 LibreOffice**：
与其给一个"看起来有页码但点进去对不上"的假功能，不如在没装时报清楚的错。
错误信息会写进 documents.error_msg，前端表格里能直接看到。
"""

from pathlib import Path

from app.services import convert
from app.services.parsing.pdf import TextPage, parse_pdf


class DocxNeedsLibreOffice(RuntimeError):
    """没装 LibreOffice 时的专用异常，便于上层给出可读的提示。"""


def parse_docx(path: str | Path) -> list[TextPage]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"找不到文件：{path}")

    if not convert.is_available():
        raise DocxNeedsLibreOffice(
            "DOCX 需要先转成 PDF 才能按页索引，请安装 LibreOffice 后重新上传"
        )

    pdf = convert.to_pdf(path)
    if pdf is None:
        # 把 LibreOffice 的真实报错带出来，否则用户只看到"转换失败"四个字
        detail = convert.last_error or "（LibreOffice 没有输出错误信息）"
        raise DocxNeedsLibreOffice(f"DOCX 转 PDF 失败：{detail[:200]}")

    return parse_pdf(pdf)
