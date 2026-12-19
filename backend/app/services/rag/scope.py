"""检索和问答共用的课件边界。在排序前过滤，空集合不扩大为全课程。"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Document


def indexed_ids(db: Session, course_id: int, selected: list[int] | None = None,
                media: str | None = None) -> set[int]:
    records = dict(db.execute(select(Document.id, Document.media_type).where(
        Document.course_id == course_id, Document.status == "indexed")).all())
    targets = set(selected) if selected is not None else set(records)
    if not targets.issubset(records):
        raise HTTPException(400, "所选课件不属于本课程或索引尚未完成，请重新选择。")
    return {i for i in targets if not media or records[i] == media}
