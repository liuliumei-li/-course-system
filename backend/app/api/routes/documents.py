"""文档接口：索引状态查询、原始文件读取、重建索引。"""

from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.deps import (
    assert_document_access,
    assert_document_owner,
    get_current_user,
    get_current_user_flexible,
    require_teacher,
)
from app.core.paths import resolve_storage_path
from app.db.models import Chunk, Document, User
from app.db.session import get_db
from app.schemas.document import DocumentOut
from app.services import bm25_index, vector_store
from app.services.indexing import index_document

router = APIRouter()

# 浏览器对不同容器要求不同的 MIME，给错会变成下载而不是播放
_VIDEO_MIME = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
}


def _video_mime(suffix: str) -> str:
    return _VIDEO_MIME.get(suffix.lower(), "video/mp4")


def to_document_out(document: Document) -> DocumentOut:
    """ORM → 出参。抽成函数，是为了上传接口能复用它（避免两处各写一遍映射）。"""
    return DocumentOut.model_validate(document)


@router.get("/{document_id}", response_model=DocumentOut, summary="查询文档索引状态")
def get_document(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Document:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"文档 {document_id} 不存在")
    assert_document_access(document, user, db)
    return document


@router.post(
    "/{document_id}/reindex",
    response_model=DocumentOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="重建索引（教师；改了切块参数、或新装了 LibreOffice 之后用）",
)
def reindex_document(
    document_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(require_teacher),
) -> Document:
    """把文档打回 pending 并重新跑一遍索引。

    典型用途：
      - 后装了 LibreOffice，之前索引的 PPT/DOCX 需要重新转换出预览 PDF
      - 调整了 chunk_size / chunk_overlap
      - 之前索引失败，修好原因后重试
    """
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"文档 {document_id} 不存在")
    assert_document_owner(document, user, db)

    # 清掉上次的错误信息，否则前端会一直显示旧的失败原因
    document.status = "pending"
    document.error_msg = ""
    db.commit()
    db.refresh(document)

    background.add_task(index_document, document.id)
    return document


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除文档（教师；文件 + 知识块 + 向量一起清）",
)
def delete_document(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_teacher),
) -> Response:
    """删除一份课件，三个存储都要动，缺一个就会留下"幽灵数据"。

    顺序很重要：**先删向量，再删文件，最后删记录**。
      - 向量和文件是"可重建/可再生"的，先删它们，失败后果可控；
      - 记录最后删，一旦删了记录但向量还在，检索就会命中一个查不到出处的块。
    chunks 不用手动删：documents 的外键是 ON DELETE CASCADE，
    且 session.py 里开了 PRAGMA foreign_keys=ON，数据库会自动级联。
    """
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"文档 {document_id} 不存在")
    assert_document_owner(document, user, db)

    course_id = document.course_id

    # 1) 向量库
    vector_store.delete_document(document_id)

    # 2) 磁盘文件：原文件 + 转换出来的预览 PDF
    for raw in (document.stored_path, document.converted_path):
        if raw:
            path = resolve_storage_path(raw)
            try:
                path.unlink(missing_ok=True)
            except OSError:
                # 文件被占用（比如正被 PDF 阅读器打开）时不要让删除整个失败
                pass

    # 3) 数据库记录（chunks 由外键级联删除）
    db.delete(document)
    db.commit()

    # 4) BM25 是内存索引，不清掉的话已删内容还能被关键词检索命中
    bm25_index.invalidate(course_id)

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{document_id}/segments")
def video_segments(document: Document = Depends(get_document), db: Session = Depends(get_db)):
    if document.media_type != "video":
        raise HTTPException(400, "请选择视频课件")
    from app.services.rag.prompt import strip_location_prefix
    rows = db.query(Chunk).filter_by(document_id=document.id, course_id=document.course_id,
                                     location_type="time").order_by(Chunk.location_value, Chunk.chunk_index)
    return [{"chunk_id": f"{document.id}:{c.chunk_index}", "start": c.location_value,
             "text": strip_location_prefix(c.content)} for c in rows]


@router.get("/{document_id}/file", summary="读取原始文件（供 iframe / video 内联预览）")
def get_document_file(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user_flexible),
) -> FileResponse:
    """返回可在浏览器里直接预览的文件。

    三种情况：
      1. PPT/DOCX 且转换成功 → 返回转出来的 PDF（浏览器能直接渲染）
      2. 原始 PDF            → 原样返回
      3. PPT/DOCX 但没装 LibreOffice → 415 + 可读提示，而不是返回一个打不开的文件

    前端用 <iframe src=".../file#page=12"> 打开，
    浏览器的内置 PDF 查看器会自动跳到第 12 页——
    这样不必引入 pdf.js，也不用自己画 canvas。

    inline 而不是 attachment：让浏览器直接渲染而不是弹下载框。
    """
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail=f"文档 {document_id} 不存在")
    assert_document_access(document, user, db)

    media_type = document.media_type or "pdf"

    if media_type == "video":
        # 视频直接返回原文件：<video> 标签靠 Range 请求拖动进度条，
        # FileResponse 会自动处理 206 Partial Content。
        path = resolve_storage_path(document.stored_path)
        if not path.exists():
            raise HTTPException(status_code=410, detail=f"文件已丢失：{document.filename}")
        return FileResponse(
            path,
            media_type=_video_mime(path.suffix),
            filename=document.filename,
            content_disposition_type="inline",
        )

    converted = resolve_storage_path(document.converted_path) if document.converted_path else None

    if converted is not None and converted.exists():
        # 有转换产物就优先用它：PPT/DOCX 也能像 PDF 一样翻页
        return FileResponse(
            converted,
            media_type="application/pdf",
            filename=f"{Path(document.filename).stem}.pdf",
            content_disposition_type="inline",
        )

    if media_type == "pdf":
        path = resolve_storage_path(document.stored_path)
        if not path.exists():
            raise HTTPException(status_code=410, detail=f"文件已丢失：{document.filename}")
        return FileResponse(
            path,
            media_type="application/pdf",
            filename=document.filename,
            content_disposition_type="inline",
        )

    raise HTTPException(
        status_code=415,
        detail=(
            f"{media_type.upper()} 需要先用 LibreOffice 转成 PDF 才能在线预览，"
            "请安装后对该文档点「重建索引」"
        ),
    )