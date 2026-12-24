import unittest
from datetime import timedelta
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from unittest.mock import patch

from app.api.routes import assignments as api
from app.core.clock import utc_now, school_time
from app.core.deps import get_current_user
from app.db.session import get_db
from app.db.models import Assignment, AnswerSheet, Course, CourseMember, User


class AssignmentTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        Course.metadata.create_all(engine)
        db = self.db = Session(engine, expire_on_commit=False)
        self.addCleanup(db.close)
        self.users = [User(id=i, username=str(i), role="teacher" if i in (1,4) else "student",
                           password_hash="test") for i in range(1,6)]
        db.add_all(self.users + [Course(id=1, owner_id=1, name="软件工程", code="A"),
                                CourseMember(course_id=1, user_id=2), CourseMember(course_id=1, user_id=3)])
        db.commit()
        app = FastAPI()
        app.include_router(api.router, prefix="/{course_id}")
        self.actor = 1
        app.dependency_overrides[get_current_user] = lambda: self.users[self.actor-1]
        app.dependency_overrides[get_db] = lambda: db
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.plan = dict(title="测试", deadline=school_time(utc_now()+timedelta(days=1)).isoformat(),
                         questions=[dict(kind="judge", stem="需求会变化吗", answer="正确", max=10, topic="需求")])

    def test_access(self):
        self.db.add(Assignment(course_id=1, title="草稿", deadline=utc_now(), questions=[]))
        self.db.commit()
        self.assertEqual(len(self.client.get("/1").json()), 1)
        self.actor = 2
        self.assertEqual(self.client.get("/1").json(), [])
        self.assertEqual(self.client.get("/1?demo=true").status_code, 403)
        for self.actor in (4,5):
            self.assertEqual(self.client.get("/1").status_code, 403)

    def publish(self):
        r = self.client.post("/1", json=self.plan)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.client.post("/1/1/publish?revision=1").status_code, 200)
        self.actor = 2

    def test_publish(self):
        self.publish()
        self.assertNotIn("answer", self.client.get("/1/1").json()["questions"][0])
        self.assertEqual(self.client.post("/1", json=self.plan).status_code, 403)
        self.actor = 1
        self.assertEqual(self.client.put("/1/1", json=self.plan).status_code, 409)
        self.assertEqual(self.client.post("/1/1/publish?revision=1").status_code, 409)
        self.plan["questions"][0]["chunk"] = 999
        self.assertEqual(self.client.post("/1", json=self.plan).status_code, 400)

    def test_submit(self):
        self.publish()
        url = "/1/1/respond"
        data = dict(answers=["正确"], version=0)
        self.assertEqual(self.client.post(url, json=data).json()["version"], 1)
        self.assertEqual(self.client.post(url, json=data).status_code, 409)
        self.assertEqual(self.client.get("/1/1").json()["answers"], ["正确"])
        self.actor = 3
        self.assertEqual(self.client.get("/1/1").json()["answers"], [""])
        self.actor = 2
        data["version"] = 1
        self.assertEqual(self.client.post(url+"?submit=true", json=data).status_code, 200)
        self.assertEqual(self.client.post(url+"?submit=true", json=data).status_code, 409)
        self.assertNotIn("answer", self.client.get("/1/1").json()["questions"][0])
        self.actor = 3
        self.db.get(Assignment, 1).deadline = utc_now()
        self.db.commit()
        self.assertEqual(self.client.post(url, json=data).status_code, 409)

    def test_review(self):
        self.plan["questions"].append(dict(kind="short",stem="举例说明",answer="举例",max=20,topic="需求"))
        self.publish()
        with patch.object(api.practice, "grade", side_effect=api.HTTPException(502,"失败")):
            r = self.client.post("/1/1/respond?submit=true",json=dict(answers=["正确","测试"],version=0))
        self.assertEqual(r.status_code,200,r.text)
        self.assertIsNone(self.client.get("/1/1").json()["marks"])
        self.assertEqual(self.client.post("/1/1/close").status_code,403)
        self.actor = 1
        people = self.client.get("/1/1").json()["people"]
        s = next(x for x in people if x["id"]==2)
        self.assertEqual((s["status"],s["accuracy"],s["answers"]),("待批改",100,["正确","测试"]))
        with patch.object(api.practice,"grade",return_value=[dict(points=6,feedback="部分")]):
            self.assertEqual(self.client.post("/1/1/students/2/retry").status_code,200)
        s = self.db.get(AnswerSheet,(1,2))
        self.assertEqual(s.marks[1]["points"],12)
        data = dict(version=s.revision,marks=[dict(points=10,feedback=""),dict(points=18,feedback="复核")])
        self.assertEqual(self.client.post("/1/1/students/2/review",json=data).status_code,200)
        self.assertEqual(self.client.post("/1/1/students/2/review",json=data).status_code,409)
        self.assertEqual(self.client.post("/1/1/close").status_code,200)
        self.actor = 2
        self.assertEqual(self.client.get("/1/1").json()["marks"][1]["points"],18)
        from app.api.routes.learning import dataset
        self.assertEqual(len(dataset(1,2,self.db,0)["errors"]),1)
        self.assertEqual(dataset(1,2,self.db,0)["overall"]["count"],0)

    def test_report(self):
        self.publish()
        self.assertEqual(self.client.get("/1/1/report").status_code,403)
        self.client.post("/1/1/respond?submit=true", json=dict(answers=["错误"],version=0))
        self.actor = 1
        report = self.client.get("/1/1/report").json()
        self.assertEqual((report["submitted"],report["enrolled"],report["average"]), (1,2,0))
        self.assertEqual(report["items"][0]["options"], {"错误":1})
        self.assertEqual(report["distribution"],[1,0,0,0,0])
        self.assertEqual(self.client.get("/1/1/students/5").status_code,404)
        self.assertEqual(self.client.get("/1/1/students/2").json()["history"][0]["score"],0)

    def test_demo(self):
        self.db.get(Course,1).code="SE2026"
        self.db.commit()
        self.publish()
        self.assertEqual(self.client.post("/1/demo").status_code,403)
        self.actor=1
        q=dict(stem="试题",kind="judge",options=["正确","错误"],answer="正确",
               source=dict(text="软件过程",filename="演示"),explanation="说明")
        with patch("app.services.learning.demo_bank",return_value=[(q,"错误")]*12):
            self.assertEqual(self.client.post("/1/demo").json()["created"],5)
            self.assertEqual(self.client.post("/1/demo").status_code,409)
        self.assertEqual(self.db.query(AnswerSheet).filter(AnswerSheet.submitted.is_not(None)).count(),100)
        self.assertEqual(len(self.client.get("/1?demo=true").json()),5)
        self.actor=2
        self.assertEqual(len(self.client.get("/1").json()),1)
        self.assertEqual(self.client.get("/1/2").status_code,404)
        self.actor=1
        self.assertEqual(self.client.delete("/1/demo").json()["removed"],5)
        self.assertEqual(self.db.query(Assignment).count(),1)
