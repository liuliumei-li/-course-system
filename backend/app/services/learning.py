"""从已交卷的快照计算个人学习记录，不重复写入错题。"""
from collections import Counter, defaultdict
import json
import re
from datetime import timedelta
from app.core.clock import school_day, school_time, utc_now
from hashlib import sha256
from pathlib import Path
from random import Random

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document, Practice


def knowledge(source: dict) -> str:
    # 优先使用明确的小节标题，略过章节封面、页码和正文句子。
    for raw in source["text"].splitlines()[:6]:
        line = raw.strip(" •#\t")
        if re.match(r"^(第.+[章节页]|《|小结|目录|https?://)", line):
            continue
        line = re.sub(r"^(?:\d+(?:\.\d+)*|[一二三四五六七八九十]+)[、.．\s]+", "", line)
        if 2 <= len(line) <= 28 and not re.search(r"[。；，：？！:;!?]", line) and not line.isdigit():
            return line
    stem = Path(source["filename"]).stem
    return re.sub(r"^第.+?章[-_ ]*", "", stem)[:36] or stem[:36]


def attempts(db: Session, course: int, user: int):
    papers = db.scalars(select(Practice).where(
        Practice.course_id == course, Practice.user_id == user, Practice.submitted_at.is_not(None)
    ).order_by(Practice.submitted_at, Practice.id))
    for paper in papers:
        for q, r in zip(paper.questions, paper.results, strict=True):
            yield dict(day=school_day(paper.submitted_at), question=q, result=r)


def analyze(rows):
    errors = {}
    types = Counter()
    topics = defaultdict(list)
    dates = defaultdict(list)
    for row in rows:
        q, r, day = row["question"], row["result"], row["day"]
        topic = knowledge(q["source"])
        topics[topic].append(r["points"])
        dates[day].append(r["points"])
        identity = (q["kind"], q["stem"], q["options"], q["source"]["filename"],
                    q["source"]["document_id"], q["source"]["location_value"])
        key = sha256(repr(identity).encode()).hexdigest()[:24]
        if r["points"] < 10:
            types[q["kind"]] += 1
            errors[key] = dict(key=key, topic=topic, day=day, question=q, result=r,
                               misses=errors.get(key, {}).get("misses", 0) + 1, streak=0)
        elif key in errors:
            errors[key]["streak"] = min(2, errors[key]["streak"] + 1)

    for e in errors.values():
        if e["streak"] == 2:
            e["mastery"] = "已掌握"
        elif e["streak"] or e["result"]["points"] > 0:
            e["mastery"] = "部分掌握"
        else:
            e["mastery"] = "未掌握"

    def stats(scores):
        return dict(count=len(scores), rate=round(100 * scores.count(10) / len(scores)),
                    score=round(10 * sum(scores) / len(scores)))

    scores = [n for group in topics.values() for n in group]
    return dict(overall=stats(scores) if scores else dict(count=0, rate=0, score=0),
                types=types, daily=[dict(day=k, **stats(v)) for k, v in sorted(dates.items())],
                topics=sorted([dict(name=k, **stats(v)) for k, v in topics.items()],
                              key=lambda x: (x["rate"], x["score"], -x["count"])),
                errors=sorted(errors.values(), key=lambda x: (x["streak"], -x["misses"])))


# 题目关联演示课件中的原始片段。每行：文档、块序号、题干、正确项、干扰项。
BANK = [
    (3, 0, "需求工程的目标是什么？", "使开发团队与涉众达成一致", "尽快完成编码"),
    (3, 1, "哪种方法适合了解现场实际流程？", "观察", "问卷"),
    (3, 2, "识别需求冲突和依赖属于什么活动？", "需求分析", "软件测试"),
    (3, 3, "需求规格说明中每条需求应具有什么特点？", "可验证、可追踪", "必须包含源代码"),
    (3, 4, "面对需求变更应先做什么？", "评估影响", "直接实施"),
    (4, 0, "软件测试的目的是什么？", "发现缺陷", "证明没有错误"),
    (5, 1, "用例图中的参与者应放在什么位置？", "系统之外", "系统之内"),
    (6, 5, "需求规约中可能存在哪种缺陷？", "模糊和自相矛盾", "条目可追踪"),
    (7, 3, "通用软件产品面向谁？", "广大客户和用户", "仅单个定制客户"),
    (8, 1, "软件过程涉及哪些阶段？", "定义、开发和维护", "仅编码"),
    (8, 8, "软件过程模型抽象描述什么？", "开发方法与过程组织结构", "硬件连接关系"),
    (8, 10, "瀑布模型的核心思想是什么？", "按线性顺序开发", "任意顺序开发"),
]


def demo_bank(db: Session, course: int):
    rows = db.execute(select(Chunk, Document.filename).join(Document).where(
        Document.course_id == course, Chunk.course_id == course, Document.status == "indexed"))
    # BANK 里的编号仅定位内置样本，实际课程按片段内容匹配，不依赖数据库主键。
    def signature(text):
        return "".join(text.split())

    index = {signature(c.content): (c, name) for c, name in rows}
    meta = Path(__file__).resolve().parents[2] / "demo_data" / "vectors_meta.json"
    template = {(m["document_id"], m["chunk_index"]): signature(m["text"].partition("\n")[2])
                for m in json.loads(meta.read_text(encoding="utf-8-sig"))}
    bank = []
    for i, (sample, pos, stem, right, wrong) in enumerate(BANK):
        match = index.get(template.get((sample, pos)))
        if not match:
            raise HTTPException(400, "模拟题库需要完整的 SE2026 演示课件，请检查课件内容和索引。")
        c, name = match
        doc = c.document_id
        source = dict(document_id=doc, filename=name, text=c.content[:600],
                      location_type=c.location_type, location_value=c.location_value)
        if i % 3 == 0:
            opts = [right, wrong] if i % 2 else [wrong, right]
            q = dict(kind="single", stem=stem, options=opts, answer="AB"[opts.index(right)])
            other = "AB"[opts.index(wrong)]
        elif i % 3 == 1:
            statement = right if i % 2 else wrong
            q = dict(kind="judge", stem=f"判断以下问答是否正确：{stem} 答：{statement}。",
                     options=["正确", "错误"], answer="正确" if statement == right else "错误")
            other = "错误" if statement == right else "正确"
        else:
            q = dict(kind="short", stem=stem, options=[], answer=right)
            other = wrong
        bank.append(({**q, "source": source, "explanation": right}, other))
    return bank


def simulate(db: Session, course: int):
    bank = demo_bank(db, course)
    rng = Random(2026)
    students = []
    for student in range(10):
        records = []
        for exam in range(8):
            day = school_time(utc_now()).date() - timedelta(days=13 - round(13 * exam / 7))
            for idx in rng.sample(range(len(bank)), 5):
                q, other = bank[idx]
                correct = rng.random() < .45 + student * .02 + exam * .04 - (idx % 3) * .04
                result = dict(points=10 if correct else 0, feedback="模拟作答",
                              response=q["answer"] if correct else other)
                records.append(dict(day=day.isoformat(), paper=exam + 1, question=q, result=result))
        students.append(records)
    return students
