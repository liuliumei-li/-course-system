"""文档接口：查询索引状态。前端每 1–2 秒轮询一次，直到 status 变为 indexed / failed。"""

from fastapi import APIRouter, Depends, HTTPException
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