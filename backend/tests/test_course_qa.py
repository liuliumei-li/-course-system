"""离线核对检索分数、追问补全、引用位置和模型拒答，不写入真实记录。"""
import asyncio
import json
from unittest import TestCase, main
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.routes import chat
from app.db.models import Course, CourseMember, Message, User
from app.services.rag.retriever import best_score, contextual_query, lacks_evidence


class CourseQA(TestCase):
    def test_retrieval_gate(self):
        self.assertTrue(lacks_evidence([]))
        self.assertEqual(best_score([dict(score=.2, pool_best=.8)]), .8)
        self.assertEqual(best_score([dict(score=.2), dict(score=.7)]), .7)

    def test_followup(self):
        history = [dict(role="user", content="需求获取有哪些方法？")]
        self.assertIn("需求获取", contextual_query("其中观察法呢？", history))
        self.assertEqual(contextual_query("什么是用例图？", history), "什么是用例图？")

    def test_ordinal(self):
        history = [dict(role="user", content="需求获取的方法？"),
                   dict(role="assistant", content="1. 访谈[1]\n2. 问卷[2]")]
        self.assertIn("问卷", contextual_query("第二种呢？", history))

    def test_rename(self):
        from fastapi import HTTPException
        from app.api.routes.conversations import Rename, rename_conversation
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Course.metadata.create_all(engine)
        with Session(engine, expire_on_commit=False) as db:
            student = User(id=2, username="s", password_hash="x", role="student")
            db.add_all([student, Course(id=1, name="课程", code="A"), CourseMember(course_id=1, user_id=2)])
            db.commit()
            conv = chat._get_or_create_conversation(db, chat.AskRequest(query="测试", course_id=1), student)
            self.assertEqual(rename_conversation(conv.id, Rename(title=" 新标题 "), db, student).title, "新标题")
            with self.assertRaises(HTTPException):
                rename_conversation(conv.id, Rename(title=" "), db, student)
            teacher = User(id=3, username="t", password_hash="x", role="teacher")
            with patch("app.api.routes.conversations.assert_course_access"), self.assertRaises(HTTPException):
                rename_conversation(conv.id, Rename(title="修改学生记录"), db, teacher)

    def test_video(self):
        s = chat._source_dict(dict(chunk_id="7:2", location_type="time", location_value=45,
                                   doc_name="UML", score=.8))
        self.assertEqual((s["document_id"], s["location_type"], s["location_value"]), (7, "time", 45))

    def test_checked(self):
        self.assertTrue(chat._checked("代码 `a[1]`", [{}])[1])
        self.assertTrue(chat._checked("内容[4]", [{}])[1])
        self.assertEqual(chat._checked("内容[1][2]", [{}]), ("内容[1]（编号无效）", False))

    def test_scope(self):
        from fastapi import HTTPException
        from app.db.models import Document, Chunk
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Course.metadata.create_all(engine)
        with Session(engine) as db:
            user = User(id=2, username="s", password_hash="x", role="student")
            db.add_all([user, Document(id=7, course_id=1, filename="v", stored_path="v",
                                      file_type="mp4", media_type="video", status="indexed"),
                        Chunk(document_id=7, course_id=1, page_no=1, chunk_index=0,
                              location_type="time", location_value=0, content="开场")])
            db.commit()
            req = chat.AskRequest(query="讲解", course_id=1, chunk_id="7:0")
            ids, hits = chat._materials(db, req)
            self.assertEqual((ids, hits[0]["text"]), ({7}, "开场"))
            conv = chat._get_or_create_conversation(db, req, user)
            req.conversation_id = conv.id
            req.chunk_id = None
            with self.assertRaises(HTTPException):
                chat._get_or_create_conversation(db, req, user)
            req.position = 0
            self.assertEqual(chat._materials(db, req)[1][0]["location_value"], 0)
            req.position = None
            req.mode = "summary"
            self.assertEqual(chat._materials(db, req)[1][0]["chunk_id"], "7:0")
            req.course_id = 2
            with self.assertRaises(HTTPException):
                chat._materials(db, req)

    def test_scoped_stream(self):
        from app.db.models import Document, Chunk, Conversation
        from app.schemas.conversation import ConversationOut
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Course.metadata.create_all(engine)
        user = User(id=2, username="demo", password_hash="x", role="student")

        async def stream(question, hits, history, mode):
            self.assertEqual(mode, "explain")
            self.assertEqual([h["chunk_id"] for h in hits], ["3:1"])
            yield "访谈[1]"
            yield "和错误编号[9]"

        async def read(response):
            return [json.loads(frame.split("data: ", 1)[1]) async for frame in response.body_iterator]

        with Session(engine, expire_on_commit=False) as db, patch.object(
            chat, "stream_answer", stream
        ), patch.object(chat, "SessionLocal", lambda: Session(engine)):
            db.add_all([user, Course(id=1, name="软件工程", code="A"), CourseMember(course_id=1, user_id=2),
                        Document(id=3, course_id=1, filename="需求", stored_path="d",
                                 file_type="pptx", status="indexed"),
                        Chunk(document_id=3, course_id=1, page_no=2, chunk_index=1,
                              location_type="page", location_value=2, content="访谈")])
            db.commit()
            req = chat.AskRequest(course_id=1, query="如何获取需求？", mode="explain", chunk_id="3:1")
            frames = asyncio.run(read(chat.ask_stream(req, db, user)))
            self.assertEqual(frames[0]["sources"][0]["location_value"], 2)
            done = frames[-1]
            self.assertNotIn("[9]", done["answer"])
            self.assertFalse(done["refused"])
            self.assertEqual(db.get(Message, done["message_id"]).content, done["answer"])
            stored = ConversationOut.model_validate(db.get(Conversation, done["conversation_id"]))
            self.assertEqual(stored.scope, {"document_ids": [3], "chunk_id": "3:1"})

    def test_model_refusal(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Course.metadata.create_all(engine)
        user = User(id=2, username="student", password_hash="x", role="student")
        request = chat.AskRequest(query="具体比例是多少？", course_id=1)
        hit = dict(chunk_id="3:0", score=1., doc_name="统计", page_no=1)
        refusal = "资料中未涉及相关内容。"

        async def stream(*args):
            yield refusal[:3]
            yield refusal[3:]

        async def read(response):
            return [json.loads(frame.split("data: ", 1)[1]) async for frame in response.body_iterator]

        with Session(engine, expire_on_commit=False) as db, patch.object(
            chat, "retrieve", return_value=[hit]
        ), patch.object(chat, "generate_answer", return_value=refusal), patch.object(
            chat, "stream_answer", stream
        ), patch.object(chat, "SessionLocal", lambda: Session(engine)):
            db.add_all([user, Course(id=1, name="课程", code="A"), CourseMember(course_id=1, user_id=2)])
            db.commit()
            answer = chat.ask(request, db, user)
            self.assertTrue(answer.refused)
            self.assertEqual(answer.sources, [])
            frames = asyncio.run(read(chat.ask_stream(request, db, user)))
            self.assertTrue(frames[-1]["refused"])
            self.assertEqual(frames[-2]["sources"], [])
            self.assertIsNone(db.get(Message, frames[-1]["message_id"]).sources)


if __name__ == "__main__":
    main()
