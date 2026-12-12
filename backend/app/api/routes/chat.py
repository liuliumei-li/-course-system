"""问答接口：检索 → 生成 → 落库。非流式与 SSE 流式各一个。"""

import json
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import assert_course_access, get_current_user
from app.db.models import Conversation, Course, Message, User
from app.db.session import SessionLocal, get_db
from app.schemas.chat import AskRequest, AskResponse, SourceRef
from app.services.rag.chain import generate_answer, stream_answer
from app.services.rag.prompt import strip_location_prefix
from app.services.rag.retriever import retrieve

router = APIRouter()
settings = get_settings()

REFUSAL_TEXT = "资料中未涉及相关内容。建议换个问法，或确认该内容是否已上传。"

# 最多带多少条历史消息进 prompt。6 条 = 3 轮问答，
# 再多会明显增加 token 成本，而追问通常只需要上一两轮
HISTORY_TURNS = 6

def _best_score(hits: list[dict[str, Any]]) -> float:
    """取候选池里最高的余弦相似度，用于拒答判断。

    两个坑：
    1. 混合检索后不能再用 hits[0]["score"]：排序依据是 RRF，第一名可能是
       BM25 命中的块（余弦分 0.0），拿它判断会"永远拒答"。
    2. 开了重排后，还要用 pool_best：重排分是 sigmoid 值，和 0.48 的余弦阈值
       不是同一个尺度；而且重排会把某些余弦高分但排序靠后的块挤出前 5，
       如果只看返回的 5 条，拒答行为会莫名其妙地变化。
    """
    return max(
        (float(h.get("pool_best") or h["score"]) for h in hits),
        default=0.0,
    )


def _source_dict(hit: dict[str, Any]) -> dict[str, Any]:
    # chunk_id 的格式是 "{document_id}:{chunk_index}"，顺手解出文档 id，
    # 前端用它拼 /api/documents/{id}/file 打开原文
    try:
        document_id = int(str(hit["chunk_id"]).split(":", 1)[0])
    except (KeyError, ValueError):
        document_id = None

    return {
        "chunk_id": hit["chunk_id"],
        "document_id": document_id,
        "doc_name": hit["doc_name"],
        "page_no": hit.get("page_no", 0),
        # 位置抽象：前端优先读这两个字段（第 N 页 / 12:34）
        "location_type": hit.get("location_type", "page"),
        "location_value": int(hit.get("location_value") or hit.get("page_no") or 0),
        # 原文片段：引用面板据此显示"模型到底读了什么"，让用户能核验。
        # 去掉内部的《文档名》位置 前缀，并截断——整段原文进 JSON 会让
        # 历史消息的体积膨胀好几倍，而用户核验只需要看开头。
        "text": strip_location_prefix(hit.get("text", ""))[:300],
        "score": round(float(hit["score"]), 4),
    }


def _assert_can_ask(db: Session, payload: AskRequest, user: User) -> None:
    """提问前的门禁：必须先能访问这门课。

    老师只能在自己课里提问，学生只能在自己选过的课里提问——
    这一道检查同时挡住了"跨课程检索"。
    """
    course = db.get(Course, payload.course_id)
    if course is None:
        raise HTTPException(status_code=404, detail=f"课程 {payload.course_id} 不存在")
    assert_course_access(course, user, db)


def _get_or_create_conversation(
    db: Session, payload: AskRequest, user: User
) -> Conversation:
    """拿到本次会话；新建时把 user_id 写死成当前用户。

    为什么要校验历史会话的归属：否则学生 A 传一个别人的 conversation_id，
    就能把自己的问题塞进 B 的对话里（还会读到 B 的历史）。
    """
    if payload.conversation_id is not None:
        conversation = db.get(Conversation, payload.conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail=f"会话 {payload.conversation_id} 不存在")
        if conversation.user_id != user.id:
            # 老师看学生会话是"只读"的，不能往里写
            raise HTTPException(status_code=403, detail="只能在自己创建的会话里提问")
        if conversation.course_id != payload.course_id:
            raise HTTPException(status_code=400, detail="会话与课程不匹配")
        return conversation

    conversation = Conversation(
        course_id=payload.course_id,
        user_id=user.id,
        title=payload.query[:20],
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def _load_history(db: Session, conversation_id: int) -> list[dict[str, str]]:
    """取该会话最近几条消息，按时序返回。

    注意：必须在"保存本次用户消息"之前调用，否则当前问题会被当成历史带一遍。
    """
    rows = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.id.desc())
        .limit(HISTORY_TURNS)
    ).all()
    return [{"role": m.role, "content": m.content} for m in reversed(rows)]


def _sse(event: str, data: dict[str, Any]) -> str:
    """SSE 帧格式：event 行 + data 行 + 空行。空行是分隔符，少一个前端就收不到。"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("", response_model=AskResponse, summary="基于课程资料问答（非流式）")
def ask(
    payload: AskRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AskResponse:
    started = time.perf_counter()
    _assert_can_ask(db, payload, user)

    conversation = _get_or_create_conversation(db, payload, user)
    history = _load_history(db, conversation.id)   # 先取历史，再存本次问题

    hits = retrieve(payload.query, payload.course_id, settings.context_top_k, history=history)
    refused = (not hits) or _best_score(hits) < settings.min_relevance_score

    if refused:
        answer_text = REFUSAL_TEXT
        used_hits: list[dict[str, Any]] = []
    else:
        answer_text = generate_answer(payload.query, hits, history)
        used_hits = hits

    latency_ms = int((time.perf_counter() - started) * 1000)

    db.add(Message(conversation_id=conversation.id, role="user", content=payload.query))
    assistant = Message(
        conversation_id=conversation.id,
        role="assistant",
        content=answer_text,
        sources=[_source_dict(h) for h in used_hits] or None,
        latency_ms=latency_ms,
    )
    db.add(assistant)
    db.commit()
    db.refresh(assistant)

    return AskResponse(
        conversation_id=conversation.id,
        message_id=assistant.id,
        answer=answer_text,
        refused=refused,
        latency_ms=latency_ms,
        sources=[SourceRef(**_source_dict(h)) for h in used_hits],
    )


@router.post("/stream", summary="基于课程资料问答（SSE 流式）")
def ask_stream(
    payload: AskRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> StreamingResponse:
    """先做检索与拒答判定（同步、快），再返回一个流。

    顺序很重要：一次 SSE 响应一旦开始，HTTP 状态码就固定成 200 了，
    所以任何可能失败的事情（参数校验、会话不存在）都必须在 return 之前做完。
    """
    started = time.perf_counter()
    _assert_can_ask(db, payload, user)

    conversation = _get_or_create_conversation(db, payload, user)
    history = _load_history(db, conversation.id)

    hits = retrieve(payload.query, payload.course_id, settings.context_top_k, history=history)
    refused = (not hits) or _best_score(hits) < settings.min_relevance_score

    used_hits = [] if refused else hits
    sources = [_source_dict(h) for h in used_hits]

    # 用户的提问先落库：即使流式中途断了，问题也留下了
    db.add(Message(conversation_id=conversation.id, role="user", content=payload.query))
    db.commit()

    conversation_id = conversation.id

    async def event_stream():
        # 1) 先推引用：前端可以立刻把"出处"渲染出来，不用等答案生成完
        yield _sse("sources", {"sources": sources})

        pieces: list[str] = []
        if refused:
            pieces.append(REFUSAL_TEXT)
            yield _sse("delta", {"text": REFUSAL_TEXT})
        else:
            async for piece in stream_answer(payload.query, used_hits, history):
                pieces.append(piece)
                yield _sse("delta", {"text": piece})

        # 2) 落库用独立 session：请求的 db 在流结束后才销毁，
        #    长时间流式传输期间它的状态不好把握，单开一个更干净
        latency_ms = int((time.perf_counter() - started) * 1000)
        session = SessionLocal()
        try:
            message = Message(
                conversation_id=conversation_id,
                role="assistant",
                content="".join(pieces),
                sources=sources or None,
                latency_ms=latency_ms,
            )
            session.add(message)
            session.commit()
            session.refresh(message)
            message_id = message.id
        finally:
            session.close()

        # 3) 收尾事件带上 message_id，前端之后可以用它点赞/点踩
        yield _sse(
            "done",
            {
                "message_id": message_id,
                "conversation_id": conversation_id,  # ← 新增
                "latency_ms": latency_ms,
                "refused": refused,
            },
        )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",   # 防止反向代理缓冲，导致"流式"变成"一次性"
        },
    )