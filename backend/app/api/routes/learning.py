"""个人错题、专项练习和独立的模拟学习记录。"""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.api.routes.practice import Database, Owner, detail, member
from app.core.deps import require_teacher
from app.db.models import Course, LearningDemo, Practice, Assignment, AnswerSheet
from app.core.clock import school_day, utc_now
from app.services.learning import analyze, attempts, simulate
from app.services.practice import InvalidOutput, Plan, _request, generate

router = APIRouter()


def dataset(course_id: int, uid: Owner, db: Database, sample: int = Query(0, ge=0, le=10)):
    demo = db.get(LearningDemo, course_id)
    if sample and not demo:
        raise HTTPException(404, "模拟数据尚未生成或已清除。")
    rows = demo.students[sample - 1] if sample else list(attempts(db, course_id, uid))
    result = analyze(rows)
    if not sample:
        # 仅合并错题，练习正确率和练习趋势不计入正式作业。
        extra = []
        papers = db.query(Assignment, AnswerSheet).join(AnswerSheet).filter(
            Assignment.course_id == course_id, Assignment.demo.is_(False), Assignment.deadline <= utc_now(),
            AnswerSheet.student_id == uid, AnswerSheet.submitted.is_not(None))
        for a,s in papers:
            if a.questions[0].get("attachment") or not s.marks or any(m["points"] is None for m in s.marks):
                continue
            for q,m,v in zip(a.questions,s.marks,s.answers):
                if m["points"] >= q["max"]:
                    continue
                source = q["source"] or dict(filename=a.title, document_id=0, location_type="page",
                                            location_value=0, text=q["topic"]+"\n"+(q["explanation"] or q["answer"]))
                extra.append(dict(day=school_day(a.deadline), question=dict(q,source=source),
                                  result=dict(m,response=v,points=round(m["points"]*10/q["max"],3))))
        if extra:
            merged = analyze(sorted(extra+rows,key=lambda row:row["day"]))
            result.update(errors=merged["errors"],types=merged["types"])
    return dict(**result, has_demo=bool(demo), sample=sample)


@router.get("")
def overview(data: dict = Depends(dataset)):
    return data


demo_access = [Depends(require_teacher), Depends(member)]


@router.get("/demo", dependencies=demo_access)
def demo_status(course_id: int, db: Database):
    return {"has_demo": db.get(LearningDemo, course_id) is not None}


@router.post("/demo", dependencies=demo_access)
def make_demo(course_id: int, db: Database):
    if db.get(Course, course_id).code != "SE2026":
        raise HTTPException(400, "仅 SE2026 演示课程支持此题库。")
    demo = db.get(LearningDemo, course_id)
    if not demo:
        demo = LearningDemo(course_id=course_id, students=simulate(db, course_id))
        db.add(demo)
        db.commit()
    return {"students": len(demo.students), "answers": sum(map(len, demo.students))}


@router.delete("/demo", dependencies=demo_access)
def clear_demo(course_id: int, db: Database):
    demo = db.get(LearningDemo, course_id)
    if demo:
        db.delete(demo)
        db.commit()
    return {"cleared": True}


class Training(BaseModel):
    mode: Literal["retry", "variant", "weak"]
    key: str | None = None
    topic: str | None = None


def find_error(data, key):
    for error in data["errors"]:
        if error["key"] == key:
            return error
    raise HTTPException(404, "未找到这道错题，请刷新页面。")


@router.post("/train", status_code=201)
def train(course_id: int, uid: Owner, db: Database, plan: Training):
    data = analyze(attempts(db, course_id, uid))
    if plan.key:
        selected = [find_error(data, plan.key)]
    else:
        selected = [e for e in data["errors"] if e["streak"] < 2 and
                    (not plan.topic or e["topic"] == plan.topic)]
    if not selected:
        raise HTTPException(400, "当前范围没有待巩固的错题。")
    if plan.mode == "weak":
        order = [t["name"] for t in data["topics"]]
        selected.sort(key=lambda e: order.index(e["topic"]) if e["topic"] in order else len(order))
    old = [e["question"] for e in selected[:5]]
    scope = {"retry": "原题重练", "variant": "举一反三", "weak": "薄弱点专项"}[plan.mode]
    db.commit()
    if plan.mode == "retry":
        questions = old
    else:
        count = min(len(old), 3)
        questions = generate(Plan(single=count, judge=0, short=0, difficulty="进阶"),
                             [q["source"] for q in old[:count]], avoid=[q["stem"] for q in old])
    p = Practice(course_id=course_id, user_id=uid, scope=scope,
                 difficulty="复习" if plan.mode == "retry" else "进阶", questions=questions)
    db.add(p)
    db.commit()
    return detail(p)


MAX_STEPS = 4
NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Advice(BaseModel):
    observation: NonBlank = Field(max_length=600)
    steps: list[NonBlank] = Field(min_length=1)

    @field_validator("steps")
    @classmethod
    def prioritize(cls, steps: list[str]) -> list[str]:
        # 模型偶尔多给几条建议，保留优先级最高的几条。
        return steps[:MAX_STEPS]


@router.post("/diagnose")
def diagnose(db: Database, key: str | None = None, data: dict = Depends(dataset)):
    if not data["overall"]["count"]:
        raise HTTPException(400, "请先完成一次练习。")
    if key:
        e = find_error(data, key)
        payload = {"question": e["question"], "last_wrong_answer": e["result"]}
        task = "比较最近一次错答和课件依据，解释可能混淆的概念，给出解题思路。"
    else:
        payload = {"overall": data["overall"], "topics": data["topics"][:12],
                   "review": [e["topic"] for e in data["errors"] if e["streak"] < 2][:8]}
        task = "根据知识点统计给出个人学习诊断和具体复习计划。rate 是满分题百分比，score 是百分制得分。样本少时说明局限。"
    db.commit()
    instruction = (
        task + '只用输入信息，中文简洁作答。格式 {"observation":"分析","steps":["行动建议"]}。'
        f'observation 为不超过 600 字的非空字符串，steps 按优先级从高到低给出 1 至 {MAX_STEPS} 条非空字符串。'
    )
    try:
        return _request(instruction, payload, Advice)
    except InvalidOutput:
        return _request(instruction + '请严格遵守字段名称、类型和长度要求。', payload, Advice)
