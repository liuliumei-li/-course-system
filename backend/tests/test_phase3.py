"""第三阶段回归：只使用内存库，不接入模型或课程存储。"""
from datetime import datetime
from unittest import TestCase, main
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.routes import analytics, auth, conversations, courses, practice
from types import SimpleNamespace
from app.db.models import Course, CourseMember, Conversation, Message, Practice, User
from app.services.learning import attempts, knowledge, analyze


class Logic(TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        Course.metadata.create_all(self.engine)
        self.db = db = Session(self.engine, expire_on_commit=False)
        self.addCleanup(db.close)
        self.t = User(id=1, username="teacher", role="teacher", password_hash="x")
        self.s = User(id=2, username="student", role="student", password_hash="x")
        self.c = Course(id=1, name="demo", code="A", owner_id=1, is_published=True)
        self.m = CourseMember(course_id=1, user_id=2)
        db.add_all([self.t, self.s, self.c, self.m, Conversation(id=1, user_id=2, course_id=1)])
        db.commit()
        self.q = dict(kind="single", stem="demo", options=list("ABCD"), answer="A",
                      source=dict(filename="demo.pdf", document_id=1, text="topic", location_value=1))

    def paper(self):
        return Practice(course_id=1, user_id=2, scope="demo", difficulty="x", questions=[self.q])

    def test_hidden(self):
        self.c.is_published = False
        self.db.commit()
        self.assertEqual(courses.list_courses(self.db, self.s), [])
        with self.assertRaises(HTTPException):
            practice.member(1, self.db, self.s)
        self.assertEqual(practice.member(1, self.db, self.t), 1)

    def test_unenrolled(self):
        self.db.delete(self.m)
        self.db.commit()
        self.assertFalse(conversations.list_conversations(1, self.db, self.s))
        self.assertEqual(analytics.course_analytics(1, self.db, self.t).conversation_count, 0)
        with self.assertRaises(HTTPException):
            conversations.delete_conversation(1, self.db, self.s)
        self.assertIsNotNone(self.db.get(Conversation, 1))

    def test_interrupted(self):
        for role in ("user", "user", "assistant"):
            self.db.add(Message(conversation_id=1, role=role, content="hello", sources=None,
                                created_at=datetime(2026, 1, 1, 17)))
        self.db.commit()
        a = analytics.course_analytics(1, self.db, self.t)
        self.assertEqual((a.question_count, a.refused_count, a.refuse_rate), (2, 1, .5))
        self.assertIsNone(a.recent_questions[-1].refused)
        self.assertEqual(a.daily[0].date, "2026-01-02")

    def test_duplicate(self):
        self.db.add(self.paper())
        self.db.commit()
        with Session(self.engine, expire_on_commit=False) as other:
            p = other.get(Practice, 1)
            one = practice.submit(practice.Submission(answers=["A"]), self.db.get(Practice, 1), self.db)
            two = practice.submit(practice.Submission(answers=["B"]), p, other)
            self.assertEqual(one["score"], 100)
            self.assertEqual(one, two)

    def test_history(self):
        self.db.add_all(self.paper() for _ in range(56))
        self.db.commit()
        self.assertEqual([p["id"] for p in practice.history(1, 2, self.db, before=4)], [3, 2, 1])

    def test_midnight(self):
        p = self.paper()
        p.submitted_at = datetime(2026, 1, 1, 17)
        p.results = [dict(points=9)]
        self.db.add(p)
        self.db.commit()
        self.assertEqual(next(attempts(self.db, 1, 2))["day"], "2026-01-02")

    def test_topic(self):
        self.assertEqual(knowledge(dict(filename="notes.pdf", text="第3章 需求工程\n3.2 需求获取方法\n访谈与问卷")), "需求获取方法")

    def test_partial(self):
        data = analyze([dict(question=dict(self.q, kind="short", options=[]), day="2026-01-01",
                             result=dict(points=9))])
        self.assertEqual((data["overall"]["score"], data["overall"]["rate"]), (90, 0))
        self.assertEqual(data["errors"][0]["mastery"], "部分掌握")

    def test_reindexed_demo(self):
        import json
        from pathlib import Path
        from app.db.models import Document, Chunk
        from app.services.learning import simulate
        from app.services.rag.prompt import strip_location_prefix
        import app

        path = Path(app.__file__).resolve().parent.parent / "demo_data" / "vectors_meta.json"
        seen = set()
        for row in json.loads(path.read_text(encoding="utf-8-sig")):
            doc_id = row["document_id"] + 100
            if doc_id not in seen:
                self.db.add(Document(id=doc_id, course_id=1, filename=f"copy-{doc_id}.pdf",
                                     stored_path="test", file_type="pdf", status="indexed"))
                seen.add(doc_id)
            text = strip_location_prefix(row["text"])
            self.db.add(Chunk(document_id=doc_id, course_id=1, page_no=row["page_no"],
                              chunk_index=row["chunk_index"], content=text, char_len=len(text)))
        self.db.commit()
        demos = simulate(self.db, 1)
        self.assertEqual([len(d) for d in demos], [40] * 10)
        self.assertTrue(all(r["question"]["source"]["document_id"] in seen for d in demos for r in d))
        self.assertFalse(list(attempts(self.db, 1, 2)))

    def test_remastery(self):
        def check(points):
            rows = [dict(day="2026-01-01", question=self.q, result=dict(points=n)) for n in points]
            return analyze(rows)["errors"][0]["mastery"]
        self.assertEqual(check([0, 10]), "部分掌握")
        self.assertEqual(check([0, 10, 10]), "已掌握")
        self.assertEqual(check([0, 10, 10, 0]), "未掌握")

    def test_republish(self):
        self.c.is_published = False
        self.db.commit()
        self.assertEqual(conversations.list_conversations(1, self.db, self.s), [])
        with self.assertRaises(HTTPException):
            courses.list_documents(1, self.db, self.s)
        self.c.is_published = True
        self.db.commit()
        self.assertEqual(len(conversations.list_conversations(1, self.db, self.s)), 1)

    def test_practice_lifecycle(self):
        from app.api.routes import learning
        from app.db.models import Chunk, Document
        from app.services.practice import Plan

        self.db.add(Document(id=1, course_id=1, filename="chapter.pdf", file_type="pdf",
                             stored_path="test", status="indexed"))
        self.db.add(Chunk(document_id=1, course_id=1, page_no=1, location_value=1,
                          chunk_index=0, content="需求分析方法\n通过访谈了解用户真实需求", char_len=20))
        self.db.commit()
        questions = [dict(self.q, explanation="解析"), dict(self.q, stem="简答", kind="short",
                                                          options=[], explanation="要点")]

        def response(instruction, payload, schema):
            fixtures = {
                "Paper": {"questions": [dict(q, source=1) for q in questions]},
                "Marks": {"marks": [dict(number=2, points=8, feedback="补充要点")]},
                "Advice": {"observation": "样本有限", "steps": ["复习"]},
            }
            return schema.model_validate(fixtures[schema.__name__])

        with patch("app.services.practice._request", side_effect=response), \
                patch("app.api.routes.learning._request", side_effect=response):
            draft = practice.create(1, Plan(single=1, judge=0, short=1), 2, self.db)
            self.assertNotIn("answer", draft["questions"][0])
            self.assertEqual(learning.dataset(1, 2, self.db, 0)["overall"]["count"], 0)
            paper = practice.owned(1, draft["id"], 2, self.db)
            graded = practice.submit(practice.Submission(answers=["B", "答案"]), paper, self.db)
            self.assertEqual(graded["score"], 40)
            report = learning.dataset(1, 2, self.db, 0)
            self.assertEqual(len(report["errors"]), 2)
            self.assertEqual(learning.diagnose(self.db, data=report).steps, ["复习"])
            key = next(e["key"] for e in report["errors"] if e["question"]["kind"] == "single")
            for _ in range(2):
                retry = learning.train(1, 2, self.db, learning.Training(mode="retry", key=key))
                paper = practice.owned(1, retry["id"], 2, self.db)
                practice.submit(practice.Submission(answers=["A"]), paper, self.db)
            errors = learning.dataset(1, 2, self.db, 0)["errors"]
            self.assertEqual([e["mastery"] for e in errors], ["部分掌握", "已掌握"])

    def test_teacher(self):
        data = dict(username="newteacher", password="12345678", role="teacher")
        with patch("app.api.routes.auth.get_settings", return_value=SimpleNamespace(teacher_invite_code="local-only")):
            with self.assertRaises(HTTPException):
                auth.register(auth.RegisterRequest(**data), self.db)
            result = auth.register(auth.RegisterRequest(**data, invite_code="local-only"), self.db)
            self.assertEqual(result.user.role, "teacher")


if __name__ == "__main__":
    main()
