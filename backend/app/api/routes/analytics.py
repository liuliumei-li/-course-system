"""学情监控：把"学生问了什么"聚合出来给老师看。

这个模块只读，不写任何数据——它的职责是让老师看清两件事：
  1. 哪些知识点被反复问（= 课件没讲清楚，或学生没找到）
  2. 哪些问题被拒答了（= 资料里没有，或措辞差太远）

这两个信号比"提问总数"有用得多：总数只说明用得勤，前两个才指向该补什么。
"""

from collections import Counter
from datetime import datetime
from typing import Any

import jieba
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import assert_course_owner, require_teacher
from app.db.models import Conversation, Course, CourseMember, Message, User
from app.db.session import get_db
from app.schemas.auth import UserOut

router = APIRouter()

# 中文高频虚词：不去掉的话，"什么""怎么""哪些"会霸占关键词榜
STOPWORDS = {
    "什么", "怎么", "为什么", "哪些", "哪个", "如何", "是否", "可以", "需要",
    "一个", "这个", "那个", "这些", "那些", "我们", "你们", "他们", "自己",
    "以及", "还有", "如果", "因为", "所以", "但是", "然后", "就是", "不是",
    "有没有", "能不能", "是不是", "怎么样", "请问", "老师", "一下", "分别",
    "区别", "介绍", "说明", "主要", "一般", "进行", "通过", "其中",
    "还要", "感觉", "现在", "之后", "之前", "时候", "怎么", "到底",
}

RECENT_LIMIT = 30
KEYWORD_LIMIT = 15


class KeywordItem(BaseModel):
    word: str
    count: int


class QuestionItem(BaseModel):
    """一条学生提问（含它得到的回答是否被拒答）。"""

    message_id: int
    conversation_id: int
    student: str
    question: str
    asked_at: datetime
    refused: bool


class DailyItem(BaseModel):
    date: str
    count: int


class AnalyticsOut(BaseModel):
    course_id: int
    course_name: str
    student_count: int
    conversation_count: int
    question_count: int
    refused_count: int
    refuse_rate: float
    keywords: list[KeywordItem]
    recent_questions: list[QuestionItem]
    daily: list[DailyItem]


def _extract_keywords(questions: list[str]) -> list[KeywordItem]:
    """分词 + 去停用词 + 频次排序。

    为什么用 jieba 而不是 TF-IDF：这里不需要"区分度"，只需要"什么被反复提到"。
    TF-IDF 在只有几十条短问题的场景里反而不稳定。
    """
    counter: Counter[str] = Counter()
    for text in questions:
        for word in jieba.cut(text):
            word = word.strip()
            if len(word) < 2 or word in STOPWORDS:
                continue
            # 丢掉纯数字/纯符号
            if not any("\u4e00" <= ch <= "\u9fff" or ch.isalpha() for ch in word):
                continue
            counter[word] += 1
    return [KeywordItem(word=w, count=n) for w, n in counter.most_common(KEYWORD_LIMIT)]


@router.get(
    "/{course_id}/analytics",
    response_model=AnalyticsOut,
    summary="学情监控（教师：高频提问、拒答率、提问趋势）",
)
def course_analytics(
    course_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_teacher),
) -> AnalyticsOut:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=404, detail=f"课程 {course_id} 不存在")
    assert_course_owner(course, user)

    # 该课程下的会话 id → 学生 id
    # 排除老师自己发起的会话：老师调试时问的问题不是"学情"，
    # 混进来会把高频词和拒答率都带偏
    conversations = db.scalars(
        select(Conversation).where(Conversation.course_id == course_id)
    ).all()
    conversations = [c for c in conversations if c.user_id != course.owner_id]
    conv_ids = [c.id for c in conversations]
    conv_student = {c.id: c.user_id for c in conversations}

    student_count = (
        db.query(CourseMember).filter(CourseMember.course_id == course_id).count()
    )

    if not conv_ids:
        return AnalyticsOut(
            course_id=course_id,
            course_name=course.name,
            student_count=student_count,
            conversation_count=0,
            question_count=0,
            refused_count=0,
            refuse_rate=0.0,
            keywords=[],
            recent_questions=[],
            daily=[],
        )

    messages = db.scalars(
        select(Message).where(Message.conversation_id.in_(conv_ids)).order_by(Message.id)
    ).all()

    # 逐条遍历，把"学生提问"和"紧随其后的助手回答"配成对
    questions: list[Message] = []
    refused_by_msg: dict[int, bool] = {}
    for index, msg in enumerate(messages):
        if msg.role != "user":
            continue
        questions.append(msg)
        # 同会话里的下一条 assistant 就是这条问题的回答
        reply = None
        for nxt in messages[index + 1 :]:
            if nxt.conversation_id != msg.conversation_id:
                continue
            if nxt.role == "assistant":
                reply = nxt
                break
        # 拒答时 sources 为 None（正常回答一定带引用快照）
        refused_by_msg[msg.id] = bool(reply is not None and reply.sources is None)

    refused_count = sum(1 for v in refused_by_msg.values() if v)

    # 学生展示名
    user_ids = {uid for uid in conv_student.values() if uid is not None}
    names = {
        u.id: (u.display_name or u.username)
        for u in db.scalars(select(User).where(User.id.in_(user_ids))).all()
    } if user_ids else {}

    recent = [
        QuestionItem(
            message_id=m.id,
            conversation_id=m.conversation_id,
            student=names.get(conv_student.get(m.conversation_id), "未知学生"),
            question=m.content,
            asked_at=m.created_at,
            refused=refused_by_msg.get(m.id, False),
        )
        for m in questions[-RECENT_LIMIT:][::-1]     # 最新的排在前面
    ]

    daily_counter: Counter[str] = Counter(
        m.created_at.strftime("%Y-%m-%d") for m in questions
    )
    daily = [
        DailyItem(date=d, count=n) for d, n in sorted(daily_counter.items())
    ]

    return AnalyticsOut(
        course_id=course_id,
        course_name=course.name,
        student_count=student_count,
        conversation_count=len(conv_ids),
        question_count=len(questions),
        refused_count=refused_count,
        refuse_rate=round(refused_count / len(questions), 4) if questions else 0.0,
        keywords=_extract_keywords([m.content for m in questions]),
        recent_questions=recent,
        daily=daily,
    )
