"""索引编排：把一个 Document 从 pending 推到 indexed。

这是 M1 唯一"既写关系库又写向量库"的地方，所以顺序很讲究：

    解析 → 切块 → 写 chunks（关系库，事实） → 向量化 → 写向量库（可重建的缓存）

关系库是事实来源，向量库是派生数据。任何一步失败，只要 chunks 还在，
就能从 chunks 重建向量，不用重新解析 PDF。
"""

from datetime import datetime
from app.services import bm25_index, vector_store
from app.core.config import get_settings
from app.core.paths import resolve_storage_path, to_storage_relative
from app.db.models import Chunk, Document
from app.db.session import SessionLocal
from app.services import asr, convert
from app.services.chunking import chunk_document, chunk_time_segments
from app.services.embedding import embed_in_batches
from app.services.parsing.docx import parse_docx
from app.services.parsing.pdf import parse_pdf
from app.services.parsing.pptx import parse_pptx

settings = get_settings()

# 送去 embedding 的文本带出处前缀：模型看到"《xx》第3页"或"《xx》12:34"，
# 回答时更容易生成正确的引用。数据库里存的是不带前缀的干净原文。
PREFIX = "《{doc_name}》{location}\n"


def _embed_prefix(doc_name: str, chunk) -> str:
    """按位置类型生成前缀：页 → 第N页，视频 → 分:秒。"""
    if chunk.location_type == "time":
        seconds = int(chunk.location_value)
        location = f"{seconds // 60}:{seconds % 60:02d}"
    else:
        location = f"第{chunk.location_value}页"
    return PREFIX.format(doc_name=doc_name, location=location)


def _load_pages(document: Document):
    """按媒介类型选解析器，产出统一的 TextPage 列表。

    约定：所有解析器都返回 [(page_no, text)]，page_no 从 1 开始。
    视频不在这里处理（它按时间窗切块，在 index_document 里单独分支）。
    """
    media_type = document.media_type or "pdf"
    # 库里存的是相对 storage 的路径，这里还原成当前机器的绝对路径
    stored = str(resolve_storage_path(document.stored_path))
    if media_type == "pptx":
        return parse_pptx(stored)
    if media_type == "docx":
        return parse_docx(stored)
    return parse_pdf(stored)


# 属于"后台正在干活"的中间态。进程重启后，这些状态不可能还在真跑着
INTERRUPTED_STATUS = ("pending", "parsing", "indexing")

INTERRUPTED_MESSAGE = "索引被中断（服务重启或代码热更新），请删除该课件后重新上传"


def recover_interrupted() -> int:
    """启动时清理"僵尸"文档，返回处理条数。

    为什么必须有：索引跑在 BackgroundTasks 的线程里，不是持久化队列。
    uvicorn 一旦重启（改代码触发 --reload 也算），线程直接消失，
    数据库里的状态却永远停在 parsing/indexing——界面上就会看到
    一个永远转圈的"解析中"，用户不知道怎么处理，只能删了重传。

    这是一个朴素但有效的补偿：**假设进程刚起来时没有任何任务在跑**，
    所有中间态都是上次留下的残骸，统一标成 failed 并给出可操作提示。
    """
    session = SessionLocal()
    try:
        docs = session.query(Document).filter(Document.status.in_(INTERRUPTED_STATUS)).all()
        for doc in docs:
            doc.status = "failed"
            doc.error_msg = INTERRUPTED_MESSAGE
        if docs:
            session.commit()
        return len(docs)
    finally:
        session.close()


def _fail(session, document_id: int, exc: Exception) -> None:
    """统一失败处理：状态转 failed，错误信息截断。"""
    session.rollback()
    document = session.get(Document, document_id)
    if document is not None:
        document.status = "failed"
        document.error_msg = f"{type(exc).__name__}: {exc}"[:500]
        session.commit()


def index_document(document_id: int) -> None:
    """后台任务入口。自己开 session，绝不复用请求上下文的 session。"""
    session = SessionLocal()
    try:
        document = session.get(Document, document_id)
        if document is None:
            return

        # ---------- 1. 解析 ----------
        document.status = "parsing"
        session.commit()

        # PPT/DOCX 顺手转一份 PDF 供预览。失败不影响索引——
        # 没有 LibreOffice 时就是"能搜到但点不进去"，比整个索引失败好。
        media_type = document.media_type or "pdf"
        stored = str(resolve_storage_path(document.stored_path))
        if media_type in ("pptx", "docx"):
            pdf = convert.to_pdf(stored)
            # 存相对路径：绝对路径换机器就失效（见 app/core/paths.py）
            document.converted_path = to_storage_relative(pdf) if pdf else ""

        if media_type == "video":
            # 视频没有"页"，走时间窗切块。
            # 用 transcribe_cached：转写是最贵的一步，缓存后重建索引只要几秒。
            segments = asr.transcribe_cached(stored)
            if not segments:
                raise ValueError("视频里没有识别出任何语音内容，可能是纯音乐或无人声")
            chunks = chunk_time_segments(
                segments, settings.video_chunk_seconds, settings.chunk_size
            )
            skipped = []
            document.page_count = 0
            document.duration_sec = segments[-1].end
        else:
            pages = _load_pages(document)
            chunks, skipped = chunk_document(
                pages, settings.chunk_size, settings.chunk_overlap
            )
            document.page_count = len(pages)
            document.duration_sec = None

        if not chunks:
            raise ValueError(
                f"没有解析出任何文本（跳过页：{skipped}），"
                "可能是扫描版 PDF，或这份课件里全是图片"
            )

        # ---------- 2. 写关系库（先清旧块，保证重建幂等） ----------
        session.query(Chunk).filter(Chunk.document_id == document.id).delete()
        session.add_all(
            [
                Chunk(
                    document_id=document.id,
                    course_id=document.course_id,
                    page_no=chunk.page_no,
                    location_type=chunk.location_type,
                    location_value=chunk.location_value,
                    chunk_index=chunk.chunk_index,
                    content=chunk.text,
                    char_len=len(chunk.text),
                )
                for chunk in chunks
            ]
        )
        # page_count / duration_sec 已在解析分支里按媒介设好，这里只更新块数
        document.chunk_count = len(chunks)
        document.status = "indexing"
        session.commit()

        # ---------- 3. 向量化 ----------
        doc_name = document.filename.rsplit(".", 1)[0]
        texts = [
            _embed_prefix(doc_name, chunk) + chunk.text
            for chunk in chunks
        ]
        vectors = embed_in_batches(texts)

        # ---------- 4. 写向量库（先删该文档旧向量，再整批写） ----------
        vector_store.upsert_chunks(
            document.id,
            [
                {
                    "course_id": document.course_id,
                    "page_no": chunk.page_no,
                    "chunk_index": chunk.chunk_index,
                    "doc_name": doc_name,
                    "text": text,
                    "embedding": vector,
                    "location_type": chunk.location_type,
                    "location_value": chunk.location_value,
                }
                for chunk, text, vector in zip(chunks, texts, vectors)
            ],
        )

        # ---------- 5. 收尾 ----------
        document.status = "indexed"
        document.indexed_at = datetime.now()
        document.error_msg = ""
        session.commit()
        # 新增块之后必须让 BM25 重建，否则新资料搜不到
        bm25_index.invalidate(document.course_id)

    except Exception as exc:  # noqa: BLE001 —— 后台任务必须吞掉所有异常
        _fail(session, document_id, exc)
    finally:
        session.close()