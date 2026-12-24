"""正式作业使用独立试卷、发布名单和答卷，按课程授权。"""
from datetime import timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile, Form, Response
from app.db.models import AssignmentFile
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.api.routes.practice import Database, member
from app.core.clock import school_time, utc_now
from app.core.deps import get_current_user, require_student, require_teacher
from app.db.models import Assignment, AnswerSheet, Chunk, Course, CourseMember, Document, Practice, User
from app.services import practice
from app.services.learning import knowledge

router = APIRouter(dependencies=[Depends(member)])
Actor = Annotated[User, Depends(get_current_user)]
Teacher = Annotated[User, Depends(require_teacher)]
Student = Annotated[User, Depends(require_student)]


def commit(db):
    try:
        db.commit()
    except (IntegrityError, StaleDataError):
        db.rollback()
        raise HTTPException(409, "记录已更新，请刷新后重试")


def lookup(course_id: int, aid: int, db: Database, user: Actor):
    a = db.get(Assignment, aid)
    if not a or a.course_id != course_id or (user.role != "teacher" and (
        a.demo or not a.published or not any(s["id"] == user.id for s in a.roster)
    )):
        raise HTTPException(404, "作业不存在")
    return a


Paper = Annotated[Assignment, Depends(lookup)]


def brief(a):
    state = "草稿" if not a.published else "已截止" if a.deadline <= utc_now() else "进行中"
    return dict(id=a.id, title=a.title, deadline=school_time(a.deadline), state=state,
                total=sum(q["max"] for q in a.questions), count=len(a.questions),
                demo=a.demo, revision=a.revision, attachment=a.questions[0].get("attachment") if a.questions else None)


@router.get("")
def listing(course_id: int, db: Database, user: Actor, demo: bool = False):
    if demo and user.role != "teacher":
        raise HTTPException(403, "仅教师可查看演示班级")
    rows = db.query(Assignment).filter_by(course_id=course_id, demo=demo).order_by(Assignment.id.desc())
    result = []
    for a in rows:
        if user.role == "teacher":
            people = monitor(a, db)
            scores = [s["score"] for s in people if s["score"] is not None]
            result.append(dict(brief(a), enrolled=len(people), submitted=sum(bool(s["submitted"]) for s in people),
                               average=round(sum(scores)/len(scores),1) if scores else None,
                               pending=sum(s["status"]=="待批改" for s in people)))
        elif a.published and any(s["id"] == user.id for s in a.roster):
            result.append(student_info(a, db.get(AnswerSheet, (a.id,user.id))))
    return result


class Question(BaseModel):
    kind: Literal["single", "judge", "short"]
    stem: str = Field(min_length=2, max_length=500)
    options: list[str] = Field(default_factory=list, max_length=4)
    answer: str = Field(min_length=1, max_length=800)
    topic: str = Field(min_length=1, max_length=60)
    explanation: str = Field(default="", max_length=1200)
    maximum: int = Field(alias="max", ge=1, le=100)
    chunk: int | None = None


class Draft(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    deadline: AwareDatetime
    questions: list[Question] = Field(min_length=1, max_length=30)
    revision: int = 0


def material(row):
    c, name = row
    return dict(document_id=c.document_id, filename=name, location_type=c.location_type,
                location_value=c.location_value, text=c.content[:600], chunk=c.id)


def materials(db, course):
    return db.query(Chunk, Document.filename).join(Document, Document.id == Chunk.document_id).filter(
        Chunk.course_id == course, Document.course_id == course, Document.status == "indexed")


class Generate(practice.Plan):
    avoid: list[str] = Field(default_factory=list, max_length=30)


@router.post("/generate")
def generate(course_id: int, plan: Generate, db: Database, teacher: Teacher):
    from sqlalchemy import func
    if not 1 <= plan.single + plan.judge + plan.short <= 10:
        raise HTTPException(422, "每次可添加 1 至 10 道题，整份作业最多 30 题")
    rows = materials(db, course_id).filter(func.length(Chunk.content) >= 12)
    if plan.document_id is not None:
        rows = rows.filter(Document.id == plan.document_id)
    sources = [material(r) for r in rows.order_by(func.random()).limit(18)]
    if not sources:
        raise HTTPException(400, "当前范围内没有可用课件")
    db.commit()
    items = practice.generate(plan, sources, avoid=plan.avoid)
    return [dict(q, chunk=q["source"]["chunk"], topic=knowledge(q["source"]), max=10) for q in items]


def write_draft(a, data, db):
    if a.published or a.demo or (a.id and a.revision != data.revision):
        raise HTTPException(409, "仅可编辑最新的未发布真实草稿")
    if not data.title.strip() or len({q.stem.strip() for q in data.questions}) != len(data.questions):
        raise HTTPException(422, "标题不可为空，题目不能重复")
    items = []
    for i, q in enumerate(data.questions, 1):
        try:
            item = practice.Item(kind=q.kind, stem=q.stem, options=q.options, answer=q.answer, source=1)
        except ValueError:
            raise HTTPException(422, f"请检查第 {i} 题的题干、选项和答案")
        if not q.topic.strip() or any(len(o)>500 for o in item.options):
            raise HTTPException(422, "请填写知识点并将选项限制在 500 字内")
        source = None
        if q.chunk is not None:
            row = materials(db, a.course_id).filter(Chunk.id == q.chunk).first()
            if not row:
                raise HTTPException(400, "原文已失效，请重新出题")
            source = material(row)
        items.append(dict(q.model_dump(by_alias=True), options=item.options, stem=item.stem,
                          answer=item.answer, source=source))
    a.questions = items
    a.title = data.title.strip()
    a.deadline = data.deadline.astimezone(timezone.utc).replace(tzinfo=None)
    db.add(a)
    commit(db)
    return brief(a)


@router.post("")
def create(course_id: int, data: Draft, db: Database, teacher: Teacher):
    return write_draft(Assignment(course_id=course_id), data, db)


@router.put("/{aid:int}")
def edit(a: Paper, data: Draft, db: Database, teacher: Teacher):
    if a.questions[0].get("attachment"):
        raise HTTPException(409, "文件作业请使用文件编辑入口")
    return write_draft(a, data, db)


@router.post("/{aid:int}/publish")
def publish(a: Paper, teacher: Teacher, db: Database, revision: int):
    if a.published or a.demo or a.deadline <= utc_now() or revision != a.revision:
        raise HTTPException(409, "请确认草稿版本并设置未来的截止时间")
    users = db.query(User).join(CourseMember, CourseMember.user_id == User.id).filter(
        CourseMember.course_id == a.course_id, User.role == "student")
    a.roster = [dict(id=u.id, name=u.display_name or u.username) for u in users]
    if not a.roster:
        raise HTTPException(400, "课程暂无学生，请先保存草稿")
    a.published = utc_now()
    commit(db)
    return brief(a)


@router.get("/{aid:int}")
def read(a: Paper, db: Database, user: Actor):
    if user.role == "teacher":
        return dict(brief(a), questions=a.questions, people=monitor(a, db))
    sheet = db.get(AnswerSheet, (a.id, user.id))
    exposed = graded(sheet) and utc_now() >= a.deadline
    questions = a.questions if exposed else [{k:q[k] for k in ("kind","stem","options","max")} for q in a.questions]
    return dict(student_info(a, sheet), questions=questions, answers=sheet.answers if sheet else [""]*len(questions),
                version=sheet.revision if sheet else 0, marks=sheet.marks if exposed else None)


def student_info(a, sheet):
    done = bool(sheet and sheet.submitted)
    closed = utc_now() >= a.deadline
    status = ("已批改" if graded(sheet) and closed else "已提交") if done else (
        "已截止" if closed else "作答中" if sheet else "待完成")
    return dict(brief(a), status=status, done=done, saved=sum(bool(v) for v in sheet.answers) if sheet else 0,
                reminder=bool(a.reminder and not closed and not done))


class ResponseData(BaseModel):
    answers: list[Annotated[str, Field(max_length=1500)]] = Field(max_length=30)
    version: int = Field(ge=0)


@router.post("/{aid:int}/respond")
def respond(a: Paper, db: Database, user: Student, data: ResponseData, submit: bool = False):
    sheet = db.get(AnswerSheet, (a.id, user.id))
    if utc_now() >= a.deadline or (sheet and sheet.submitted):
        raise HTTPException(409, "已截止或已提交，不能再修改")
    if (sheet.revision if sheet else 0) != data.version:
        raise HTTPException(409, "其他页面已保存，请刷新后继续")
    answers = [s.strip() for s in data.answers]
    file_mode = bool(a.questions[0].get("attachment"))
    if file_mode:
        if not submit or not sheet or not db.get(AssignmentFile, (a.id,user.id)):
            raise HTTPException(422, "请先上传答卷文件")
        answers = sheet.answers
    if len(answers) != len(a.questions):
        raise HTTPException(422, "答题数量不匹配")
    for q, value in zip(a.questions, answers):
        if value and q["kind"] != "short" and value not in (
            list("ABCD") if q["kind"] == "single" else q["options"]
        ):
            raise HTTPException(422, "选项无效")
    if not sheet:
        sheet = AnswerSheet(assignment_id=a.id, student_id=user.id)
        db.add(sheet)
    sheet.answers = answers
    if submit:
        sheet.submitted = utc_now()
        sheet.marks = preliminary(a.questions, answers)
    commit(db)
    if submit and not graded(sheet) and not file_mode:
        try:
            auto_grade(a, sheet, db)
        except HTTPException:
            db.rollback()  # 已交卷，保留客观分和待复核项
    return dict(version=sheet.revision, done=submit)


def graded(sheet):
    return bool(sheet and sheet.submitted and sheet.marks and all(m["points"] is not None for m in sheet.marks))


def preliminary(questions, answers):
    marks = []
    for q, v in zip(questions, answers, strict=True):
        points = q["max"] if q["answer"] == v else 0
        if q["kind"] == "short" and v:
            points = None
        marks.append(dict(points=points, feedback="未作答" if not v else "待批改" if points is None else "自动判分"))
    return marks


def auto_grade(a, sheet, db):
    if a.questions[0].get("attachment"):
        raise HTTPException(409, "文件答卷由教师评分")
    pending = [i for i, m in enumerate(sheet.marks) if m["points"] is None]
    if not pending:
        raise HTTPException(409, "无需重复批改")
    qs = [dict(q, source=q.get("source") or {"text": q["explanation"] or q["answer"]}) for q in a.questions]
    marks = list(sheet.marks)
    answers = sheet.answers
    db.commit()
    for start in range(0, len(pending), 3):
        indices = pending[start:start+3]
        batch = practice.grade([qs[i] for i in indices], [answers[i] for i in indices])
        for i, r in zip(indices, batch, strict=True):
            marks[i] = dict(points=round(r["points"]*qs[i]["max"]/10, 1), feedback=r["feedback"])
    sheet.marks = marks
    commit(db)


def monitor(a, db):
    sheets = {s.student_id:s for s in db.query(AnswerSheet).filter_by(assignment_id=a.id)}
    people = []
    for person in a.roster:
        s = sheets.get(person["id"])
        submitted = bool(s and s.submitted)
        status = ("已批改" if graded(s) else "待批改") if submitted else (
            "未交" if utc_now() >= a.deadline else "作答中" if s else "未开始")
        objective = [s.answers[i] == q["answer"] for i,q in enumerate(a.questions)
                     if submitted and q["kind"] != "short"]
        people.append(dict(person, status=status, progress=sum(bool(x) for x in s.answers) if s else 0,
                           submitted=school_time(s.submitted) if submitted else None,
                           accuracy=round(100*sum(objective)/len(objective),1) if objective else None,
                           score=round(sum(m["points"] for m in s.marks),1) if graded(s) else None,
                           version=s.revision if submitted else None, answers=s.answers if submitted else None,
                           marks=s.marks if submitted else None, reviews=s.reviews if submitted else []))
    return people


class Mark(BaseModel):
    points: float = Field(ge=0, allow_inf_nan=False, multiple_of=0.1)
    feedback: str = Field(max_length=1500)


class Review(BaseModel):
    version: int
    marks: list[Mark]


@router.post("/{aid:int}/students/{sid}/{action}")
def review(a: Paper, sid: int, action: Literal["retry","review"], teacher: Teacher, db: Database,
           data: Review | None = None):
    sheet = db.get(AnswerSheet, (a.id, sid))
    if a.demo or not sheet or not sheet.submitted:
        raise HTTPException(409, "仅可批改已提交的真实作业")
    if action == "retry":
        auto_grade(a, sheet, db)
    else:
        if not data or sheet.revision != data.version or len(data.marks) != len(a.questions):
            raise HTTPException(409, "答卷已变更，请重新打开")
        if any(m.points>q["max"] for m,q in zip(data.marks,a.questions)):
            raise HTTPException(422, "得分不能超过题目满分")
        sheet.reviews = [*sheet.reviews, dict(teacher=teacher.id, at=school_time(utc_now()).isoformat(), previous=sheet.marks)]
        sheet.marks = [m.model_dump() for m in data.marks]
        commit(db)
    return {"ok": True}


@router.post("/{aid:int}/{action}")
def manage(a: Paper, action: Literal["close","remind"], teacher: Teacher, db: Database):
    if a.demo or not a.published or a.deadline <= utc_now():
        raise HTTPException(409, "作业未开放")
    if action == "close":
        a.deadline = utc_now()
    else:
        a.reminder = utc_now()
    commit(db)
    return brief(a)


@router.get("/{aid:int}/report")
def report(a: Paper, teacher: Teacher, db: Database):
    from collections import Counter, defaultdict
    people = monitor(a, db)
    submitted = [s for s in people if s["submitted"]]
    scores = [s["score"] for s in submitted if s["score"] is not None]
    total = sum(q["max"] for q in a.questions)
    rates = [score*100/total for score in scores]
    topics = defaultdict(lambda: [0,0])
    items = []
    for i,q in enumerate(a.questions):
        rows = [s for s in submitted if s["marks"][i]["points"] is not None]
        points = [s["marks"][i]["points"] for s in rows]
        wrong = [s["name"] for s in rows if s["marks"][i]["points"] < q["max"]]
        topics[q["topic"]][0] += sum(points)
        topics[q["topic"]][1] += len(rows)*q["max"]
        options = Counter(s["answers"][i] or "未答" for s in submitted) if q["kind"]!="short" else {}
        value = (sum(points)/q["max"] if q["kind"]=="short" else
                 sum(s["answers"][i]==q["answer"] for s in rows))
        items.append(dict(number=i+1, topic=q["topic"], stem=q["stem"], kind=q["kind"],
                          rate=round(value*100/len(rows),1) if rows else None,
                          wrong=wrong, options=options, marked=len(rows)))
    levels = sorted([dict(name=k,rate=round(v[0]*100/v[1],1)) for k,v in topics.items() if v[1]],
                    key=lambda x:x["rate"])
    return dict(enrolled=len(people), submitted=len(submitted), graded=len(scores),
                average=round(sum(scores)/len(scores),1) if scores else None,
                high=max(scores,default=None), low=min(scores,default=None),
                passed=round(sum(x>=60 for x in rates)*100/len(rates),1) if rates else None,
                excellent=round(sum(x>=90 for x in rates)*100/len(rates),1) if rates else None,
                distribution=[sum(lo<=x<hi for x in rates) for lo,hi in [(0,60),(60,70),(70,80),(80,90),(90,101)]],
                topics=levels, items=items)


@router.get("/{aid:int}/students/{sid}")
def profile(a: Paper, sid: int, teacher: Teacher, db: Database):
    from collections import defaultdict
    if not any(s["id"]==sid for s in a.roster):
        raise HTTPException(404,"该学生不在作业名单")
    papers = db.query(Assignment).filter_by(course_id=a.course_id,demo=a.demo).filter(
        Assignment.published.is_not(None)).order_by(Assignment.published)
    history, topics = [], defaultdict(lambda:[0,0])
    for exam in papers:
        if not any(p["id"]==sid for p in exam.roster):
            continue
        sheet = db.get(AnswerSheet,(exam.id,sid))
        score = None
        if graded(sheet):
            score = round(sum(m["points"] for m in sheet.marks),1)
            for q,m in zip(exam.questions,sheet.marks):
                topics[q["topic"]][0] += m["points"]
                topics[q["topic"]][1] += q["max"]
        history.append(dict(title=exam.title, score=score, total=brief(exam)["total"],
                            submitted=bool(sheet and sheet.submitted)))
    exercises = [] if a.demo else db.query(Practice).filter_by(course_id=a.course_id,user_id=sid).filter(
        Practice.submitted_at.is_not(None)).all()
    objective = [r["points"]==10 for p in exercises for q,r in zip(p.questions,p.results) if q["kind"]!="short"]
    return dict(history=history, practice=None if a.demo else len(exercises),
                accuracy=round(100*sum(objective)/len(objective),1) if objective else None,
                topics=sorted([dict(name=k,rate=round(v[0]*100/v[1],1)) for k,v in topics.items()],
                              key=lambda x:x["rate"]))


@router.post("/demo")
def seed(course_id: int, teacher: Teacher, db: Database):
    """生成独立演示名单，不创建用户或选课关系，不调用生成模型。"""
    from datetime import timedelta
    from random import Random
    from app.services.learning import demo_bank

    if db.get(Course, course_id).code != "SE2026":
        raise HTTPException(400, "演示班级仅供软件工程示例课使用")
    if db.query(Assignment).filter_by(course_id=course_id,demo=True).first():
        raise HTTPException(409, "演示班级已存在")
    bank = demo_bank(db,course_id)
    rng = Random(2026)
    now = utc_now()
    roster = [dict(id=-i,name=f"模拟学生 {i:02d}") for i in range(1,31)]
    titles = ["基础概念测验","软件过程与需求","需求分析与验证","综合巩固练习","阶段复习"]
    for k,title in enumerate(titles):
        end = now + timedelta(days=7*k-18)
        pairs = [bank[(i+2*k)%len(bank)] for i in range(10)]
        questions = [dict(q,max=10,topic=knowledge(q["source"])) for q,_ in pairs]
        a = Assignment(course_id=course_id,demo=True,title=title,deadline=end,questions=questions,
                       roster=roster if k<4 else [],published=end-timedelta(days=6) if k<4 else None)
        db.add(a)
        db.flush()
        count = [26,27,29,18,0][k]
        for i in range(1,count+1):
            answers,marks = [],[]
            for j,(q,wrong) in enumerate(pairs):
                chance = .44 + i*.014 + k*.04 - (.23 if j in (2,5) else 0)
                correct = rng.random()<chance
                answers.append(q["answer"] if correct else wrong)
                points = 10 if correct else 0
                if q["kind"]=="short" and k==3 and i<=3:
                    points = None
                marks.append(dict(points=points,feedback="模拟判分" if points is not None else "待批改"))
            db.add(AnswerSheet(assignment_id=a.id,student_id=-i,answers=answers,marks=marks,
                               submitted=min(end,now)-timedelta(minutes=20*i)))
        if k==3:
            for i in range(19,25):
                db.add(AnswerSheet(assignment_id=a.id,student_id=-i,
                                   answers=[q["answer"] if j<i-16 else "" for j,q in enumerate(questions)]))
    commit(db)
    return {"created":5}


@router.delete("/demo")
def clear_demo(course_id: int, teacher: Teacher, db: Database):
    ids = [r.id for r in db.query(Assignment).filter_by(course_id=course_id, demo=True)]
    db.query(AnswerSheet).filter(AnswerSheet.assignment_id.in_(ids)).delete(synchronize_session=False)
    db.query(Assignment).filter(Assignment.id.in_(ids),Assignment.demo.is_(True)).delete(synchronize_session=False)
    commit(db)
    return {"removed":len(ids)}


def checked_file(upload):
    from pathlib import Path
    from io import BytesIO
    from zipfile import ZipFile, BadZipFile
    import re

    limit = 20 * 1024 * 1024
    name = (upload.filename or "").strip()
    if not name or len(name)>180 or re.search(r'[\\/:*?"<>|\x00-\x1f]',name):
        raise HTTPException(422, "请使用不含特殊字符且不超过 180 字的文件名")
    raw = upload.file.read(limit+1)
    if not raw or len(raw)>limit:
        raise HTTPException(413, "文件不能为空，且不能超过 20 MB")
    ext = Path(name).suffix.lower()
    signatures = {".pdf":b"%PDF-", ".jpg":b"\xff\xd8\xff", ".jpeg":b"\xff\xd8\xff",
                  ".png":b"\x89PNG\r\n\x1a\n"}
    office = {".docx":"word/document.xml",".pptx":"ppt/presentation.xml",".xlsx":"xl/workbook.xml"}
    valid = ext in signatures and raw.startswith(signatures[ext])
    if ext in office or ext==".zip":
        try:
            with ZipFile(BytesIO(raw)) as archive:
                valid = bool(archive.namelist()) if ext==".zip" else office[ext] in archive.namelist()
        except (BadZipFile, ValueError):
            valid = False
    if ext==".txt":
        valid = b"\0" not in raw
    if not valid:
        raise HTTPException(422,"文件格式不支持或内容与扩展名不符")
    return name,raw


@router.post("/file-draft")
def save_file_draft(course_id: int, teacher: Teacher, db: Database, title: str = Form(max_length=100),
                    deadline: AwareDatetime = Form(), instructions: str = Form(max_length=1500),
                    points: int = Form(ge=1,le=1000), aid: int = Form(0), revision: int = Form(0),
                    upload: UploadFile | None = None):
    if not title.strip() or not instructions.strip():
        raise HTTPException(422,"请填写标题和作业要求")
    a = lookup(course_id,aid,db,teacher) if aid else Assignment(course_id=course_id)
    if aid and (a.demo or a.published or a.revision!=revision or not a.questions[0].get("attachment")):
        raise HTTPException(409,"仅可修改最新的文件作业草稿")
    old = db.get(AssignmentFile,(aid,0)) if aid else None
    if upload:
        filename,content = checked_file(upload)
    elif old:
        filename = old.filename
    else:
        raise HTTPException(422,"请上传作业文件")
    a.title=title.strip()
    a.deadline=deadline.astimezone(timezone.utc).replace(tzinfo=None)
    a.questions=[dict(kind="short",stem=instructions.strip(),options=[],topic="文件作业",max=points,
                      answer="",explanation="",source=None,attachment=filename)]
    if aid:
        a.revision+=1
    db.add(a)
    try:
        db.flush()
    except StaleDataError:
        db.rollback()
        raise HTTPException(409,"草稿已变更，请刷新")
    if upload:
        record=old or AssignmentFile(assignment_id=a.id,owner=0)
        record.filename,record.content=filename,content
        db.add(record)
    commit(db)
    return brief(a)


@router.post("/{aid:int}/files/answer")
def upload_answer(a: Paper, user: Student, db: Database, upload: UploadFile, version: int = Form(ge=0)):
    if not a.questions[0].get("attachment") or a.deadline<=utc_now():
        raise HTTPException(409,"当前作业不接受文件上传")
    sheet=db.get(AnswerSheet,(a.id,user.id))
    if (sheet and sheet.submitted) or (sheet.revision if sheet else 0)!=version:
        raise HTTPException(409,"答卷已提交或已更新，请刷新")
    name,content=checked_file(upload)
    if sheet:
        sheet.revision+=1
    else:
        sheet=AnswerSheet(assignment_id=a.id,student_id=user.id)
        db.add(sheet)
    sheet.answers=[name]
    record=db.get(AssignmentFile,(a.id,user.id)) or AssignmentFile(assignment_id=a.id,owner=user.id)
    record.filename,record.content=name,content
    db.add(record)
    commit(db)
    return dict(filename=name,version=sheet.revision)


@router.get("/{aid:int}/files/{owner:int}")
def download(a: Paper, owner: int, user: Actor, db: Database):
    from urllib.parse import quote
    if owner:
        if user.role=="student" and user.id!=owner:
            raise HTTPException(403,"只能下载自己的答卷")
        sheet=db.get(AnswerSheet,(a.id,owner))
        if not sheet or (user.role=="teacher" and not sheet.submitted):
            raise HTTPException(404,"暂无已提交的答卷")
    file=db.get(AssignmentFile,(a.id,owner))
    if not file:
        raise HTTPException(404,"文件不存在")
    return Response(file.content,media_type="application/octet-stream",headers={
        "Content-Disposition":"attachment; filename*=UTF-8''"+quote(file.filename,safe=""),
        "X-Content-Type-Options":"nosniff","Cache-Control":"private, no-store"})


inbox = APIRouter()


@inbox.get("")
def notices(db: Database, user: Actor):
    """每份正式作业只保留当前有效的提醒，未读标记按事件版本隔离。"""
    from datetime import timedelta
    from sqlalchemy.orm import load_only
    from app.db.models import AssignmentReceipt

    teacher = user.role == "teacher"
    now = utc_now()
    query = db.query(Assignment, Course.name).join(Course, Course.id == Assignment.course_id).filter(
        Assignment.demo.is_(False), Assignment.published.is_not(None))
    if teacher:
        query = query.filter(Course.owner_id == user.id)
    else:
        query = query.join(CourseMember, CourseMember.course_id == Course.id).filter(
            CourseMember.user_id == user.id, Course.is_published.is_(True))
    papers = [(a,name) for a,name in query.options(load_only(
        Assignment.id, Assignment.title, Assignment.course_id, Assignment.roster,
        Assignment.published, Assignment.deadline, Assignment.reminder
    )) if teacher or any(p["id"]==user.id for p in a.roster)]
    if not papers:
        return []
    sheets = db.query(AnswerSheet).options(load_only(
        AnswerSheet.assignment_id, AnswerSheet.student_id, AnswerSheet.submitted,
        AnswerSheet.revision, AnswerSheet.marks
    )).filter(AnswerSheet.assignment_id.in_([a.id for a,_ in papers]), AnswerSheet.submitted.is_not(None))
    if not teacher:
        sheets = sheets.filter(AnswerSheet.student_id == user.id)
    by_assignment = {}
    for s in sheets:
        by_assignment.setdefault(s.assignment_id, []).append(s)
    seen = {(r.assignment_id,r.event) for r in db.query(AssignmentReceipt).filter_by(user_id=user.id)}
    result = []
    for a,name in papers:
        group = by_assignment.get(a.id, [])
        if teacher:
            if not group:
                continue
            pending = sum(not graded(s) for s in group)
            stamp = max(s.submitted for s in group)
            event = f"submit:{stamp.isoformat()}:{len(group)}"
            label = f"待批改 {pending} 份" if pending else f"已交 {len(group)} 份"
        elif group:
            s = group[0]
            if now < a.deadline or not graded(s):
                continue
            stamp = a.deadline
            event = f"grade:{s.revision}"
            label = "成绩已公布"
        elif now >= a.deadline:
            continue
        else:
            due = a.deadline - timedelta(hours=24)
            stamp = max(a.published, a.reminder or a.published)
            if a.reminder and (now < due or a.reminder >= due):
                label = "教师催交"
            elif now >= due > a.published:
                stamp = due
                label = "即将截止"
            else:
                label = "新作业"
            event = label + ":" + stamp.isoformat()
        result.append(dict(id=a.id, course_id=a.course_id, course=name, title=a.title,
                           event=event, label=label, unread=(a.id,event) not in seen,
                           deadline=school_time(a.deadline), stamp=school_time(stamp)))
    return sorted(result, key=lambda n:(n["unread"],n["stamp"],n["id"]), reverse=True)


class Receipt(BaseModel):
    id: int
    event: str = Field(max_length=120)


@inbox.post("/read")
def acknowledge(items: list[Receipt], db: Database, user: Actor):
    from app.db.models import AssignmentReceipt
    wanted = {(item.id,item.event) for item in items}
    for n in notices(db,user):
        if n["unread"] and (n["id"],n["event"]) in wanted:
            db.add(AssignmentReceipt(user_id=user.id, assignment_id=n["id"], event=n["event"]))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    return notices(db,user)
