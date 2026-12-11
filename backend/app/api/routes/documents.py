"""文档接口：索引状态查询、原始 PDF 读取。"""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db.models import Document
from app.db.session import get_db
from app.schemas.document import DocumentOut

router = APIRouter()


def to_document_out(document: Document) -> DocumentOut:
    """ORM → 出参。抽成函数，是为了上传接口能复用它（避免两处各写一遍映射）。"""
    return DocumentOut.model_validate(document)


@router.get("/{document_id}", response_model=DocumentOut, summary="查询文档索引状态")
def get_document(document_id: int, db: Session = Depends(get_db)) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"文档 {document_id} 不存在")
    return document


@router.get("/{document_id}/file", summary="读取原始 PDF（供前端内联预览）")
def get_document_file(document_id: int, db: Session = Depends(get_db)) -> FileResponse:
    """把上传的原始 PDF 原样返回。

    前端用 <iframe src=".../file#page=12"> 打开，
    浏览器的内置 PDF 查看器会自动跳到第 12 页——
    这样不必引入 pdf.js，也不用自己画 canvas。

    inline 而不是 attachment：让浏览器直接渲染而不是弹下载框。
    中文字节要正确出现在文件名里，所以用 filename* 的 RFC 5987 写法。
    """
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"文档 {document_id} 不存在")

    path = Path(document.stored_path)
    if not path.exists():
        raise HTTPException(status_code=410, detail=f"文件已丢失：{document.filename}")

    return FileResponse(
        path,
        media_type="application/pdf",
        filename=document.filename,
        content_disposition_type="inline",
    )