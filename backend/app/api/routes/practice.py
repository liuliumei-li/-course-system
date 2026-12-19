"""课程内个人练习。提交前仅下发题干和可选项。"""
from app.core.clock import school_time, utc_now
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.deps import assert_course_access, get_current_user, require_student
from app.db.models import Chunk, Course, Document, Practice, User
from app.db.session import get_db
from app.services.practice import Plan, generate, grade

router = APIRouter()
Database = Annotated[Session, Depends(get_db)]


def member(course_id: int, db: Database, user: User = Depends(get_current_user)) -> int:
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(404, "课程不存在")
    assert_course_access(course, user, db)
    return user.id


def student_owner(uid: int = Depends(member), _: User = Depends(require_student)) -> int:
    return uid


Owner = Annotated[int, Depends(student_owner)]


def owned(course_id: int, practice_id: int, uid: Owner, db: Database) -> Practice:
    paper = db.get(Practice, practice_id)
    if not paper or paper.course_id != course_id or paper.user_id != uid:
        raise HTTPException(404, "练习不存在")
    return paper


Personal = Annotated[Practice, Depends(owned)]


def summary(p: Practice) -> dict:
    return dict(id=p.id, scope=p.scope, difficulty=p.difficulty, score=p.score,
                created_at=school_time(p.created_at),
                submitted_at=school_time(p.submitted_at) if p.submitted_at else None)


def detail(p: Practice) -> dict:
    if p.submitted_at:
        items = [{**q, **r} for q, r in zip(p.questions, p.results, strict=True)]
    else:
        items = [{k: q[k] for k in ("kind", "stem", "options")} for q in p.questions]
    return {**summary(p), "questions": items}


@router.get("")
def history(course_id: int, uid: Owner, db: Database, before: int | None = None):
    stmt = select(Practice).where(Practice.course_id == course_id, Practice.user_id == uid)
    if before is not None:
        stmt = stmt.where(Practice.id < before)
    return [summary(p) for p in db.scalars(stmt.order_by(Practice.id.desc()).limit(50))]


@router.get("/{practice_id}")
def read(p: Personal):
    return detail(p)


@router.post("", status_code=201)
def create(course_id: int, plan: Plan, uid: Owner, db: Database):
    count = plan.single + plan.judge + plan.short
    if not 1 <= count <= 10:
        raise HTTPException(422, "每套练习请选择 1 到 10 道题。")
    stmt = select(Chunk, Document.filename).join(Document, Chunk.document_id == Document.id).where(
        Document.course_id == course_id, Chunk.course_id == course_id,
        Document.status == "indexed", func.length(func.trim(Chunk.content)) >= 12,
    )
    if plan.document_id is not None:
        stmt = stmt.where(Document.id == plan.document_id)
    rows = db.execute(stmt.order_by(func.random()).limit(max(12, count * 3))).all()
    if not rows:
        raise HTTPException(400, "没有可用于出题的已索引内容，请更换课件。")
    scope = rows[0].filename if plan.document_id is not None else "全部课件"
    materials = [dict(document_id=c.document_id, filename=name, location_type=c.location_type,
                      location_value=c.location_value, text=c.content[:600]) for c, name in rows]
    db.commit()  # 模型调用期间释放 SQLite 连接
    questions = generate(plan, materials)
    p = Practice(course_id=course_id, user_id=uid, scope=scope,
                 difficulty=plan.difficulty, questions=questions)
    db.add(p)
    db.commit()
    db.refresh(p)
    return detail(p)


class Submission(BaseModel):
    answers: list[Annotated[str, Field(max_length=1500)]] = Field(min_length=1, max_length=10)


@router.post("/{practice_id}/submit")
def submit(payload: Submission, p: Personal, db: Database):
    if p.submitted_at:
        return detail(p)
    pid, questions = p.id, p.questions
    db.commit()
    results = grade(questions, payload.answers)
    score = round(sum(r["points"] for r in results) * 10 / len(results))
    # 两个标签页同时交卷时，只有第一次成功的提交可以写入成绩。
    db.execute(update(Practice).where(Practice.id == pid, Practice.submitted_at.is_(None)).values(
        results=results, score=score, submitted_at=utc_now()
    ))
    db.commit()
    db.refresh(p)
    return detail(p)
