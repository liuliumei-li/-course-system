"""鉴权自检：把权限规则逐条打一遍，打印 PASS / FAIL。

用法（backend 目录，uvicorn 已启动）：
    python scripts/check_auth.py

设计意图：
    权限这种东西，"看起来对"和"真的对"差很远——
    少写一个 Depends，接口就悄悄裸奔了，但页面上完全看不出来。
    这个脚本用两个真实账号去撞每一条边界，撞不动的才算通过。

注意：脚本会临时建课、建会话，结束后自己清理。
"""

import sys
import time
from contextlib import ExitStack
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

BASE = "http://127.0.0.1:8000/api"
TIMEOUT = 60.0

results: list[tuple[str, bool, str]] = []


def check(step: str, ok: bool, detail: str = "") -> None:
    results.append((step, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {step:<34} {detail}")


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def main() -> None:
    # ExitStack 保证**出异常也清理**：之前把清理写在函数末尾，
    # 中途 AssertionError / NameError 一抛，临时课程就留在库里了。
    with httpx.Client(base_url=BASE, timeout=TIMEOUT) as c, ExitStack() as stack:
        # ---------- 未登录 ----------
        r = c.get("/courses")
        check("未登录访问课程列表 → 401", r.status_code == 401, f"HTTP {r.status_code}")

        r = c.post("/auth/login", json={"username": "teacher", "password": "wrong-password"})
        check("错误密码 → 401", r.status_code == 401, f"HTTP {r.status_code}")

        # ---------- 登录 ----------
        r = c.post("/auth/login", json={"username": "teacher", "password": "teacher123"})
        if r.status_code != 200:
            check("教师登录", False, r.text[:60])
            return
        teacher = r.json()["access_token"]
        th = auth_header(teacher)
        check("教师登录", True, r.json()["user"]["display_name"])

        r = c.post("/auth/login", json={"username": "student", "password": "student123"})
        student = r.json()["access_token"]
        sh = auth_header(student)
        check("学生登录", r.status_code == 200, r.json()["user"]["display_name"])

        # ---------- 每角色必须自带 token ----------
        r = c.post("/search", json={"query": "用例图", "course_id": 1, "top_k": 3})
        check("未登录检索 → 401", r.status_code == 401, f"HTTP {r.status_code}")

        # ---------- 建课 ----------
        code = f"AUTH{int(time.time()) % 100000}"
        r = c.post("/courses", json={"name": "鉴权自检课", "code": code, "description": ""}, headers=th)
        created = r.status_code == 201
        check("教师建课 → 201", created, f"code={code}")
        if not created:
            return
        cid = r.json()["id"]
        stack.callback(lambda i=cid: c.delete(f"/courses/{i}", headers=th))

        r = c.post("/courses", json={"name": "学生不该能建", "code": code + "S", "description": ""}, headers=sh)
        check("学生建课 → 403", r.status_code == 403, f"HTTP {r.status_code}")

        # ---------- 发布开关 ----------
        # 新建课程默认是"未发布"：老师要先传课件，再打开发布开关。
        # 这一步很关键——没发布就选课，学生会被 403 挡住（这才是设计意图）
        detail = c.get(f"/courses/{cid}", headers=th).json()
        check("新建课程默认未发布", detail["is_published"] is False, f"is_published={detail['is_published']}")

        avail_before = [x["id"] for x in c.get("/courses/available", headers=sh).json()]
        check("未发布时学生可选里没有它", cid not in avail_before, f"可选项={avail_before[:5]}")

        r = c.post(f"/courses/{cid}/enroll", headers=sh)
        check("未发布时选课 → 403", r.status_code == 403, f"HTTP {r.status_code}")

        r = c.patch(f"/courses/{cid}", json={"is_published": True}, headers=th)
        check("教师发布课程 → 200", r.status_code == 200 and r.json()["is_published"] is True, f"HTTP {r.status_code}")

        r = c.patch(f"/courses/{cid}", json={"is_published": False}, headers=sh)
        check("学生改发布状态 → 403", r.status_code == 403, f"HTTP {r.status_code}")

        # ---------- 未选课的边界 ----------
        r = c.get(f"/courses/{cid}", headers=sh)
        check("学生看未选课程 → 403", r.status_code == 403, f"HTTP {r.status_code}")

        r = c.get("/courses/available", headers=sh)
        ids = [x["id"] for x in r.json()] if r.status_code == 200 else []
        check("发布后可选课程里能看到它", cid in ids, f"可选项={ids[:5]}")

        r = c.get("/courses/available", headers=th)
        check("教师调可选接口 → 403", r.status_code == 403, f"HTTP {r.status_code}")

        # ---------- 选课 ----------
        r = c.post(f"/courses/{cid}/enroll", headers=sh)
        check("学生选课 → 204", r.status_code == 204, f"HTTP {r.status_code}")

        r = c.get(f"/courses/{cid}", headers=sh)
        check("选课后可访问 → 200", r.status_code == 200, f"HTTP {r.status_code}")

        r = c.get(f"/courses/{cid}/members", headers=th)
        names = [m["username"] for m in r.json()] if r.status_code == 200 else []
        check("教师看选课名单", r.status_code == 200 and "student" in names, f"{names}")

        # ---------- 删除边界 ----------
        r = c.delete(f"/courses/{cid}", headers=sh)
        check("学生删课 → 403", r.status_code == 403, f"HTTP {r.status_code}")

        # ---------- 跨课程检索 ----------
        # 用一门学生没选的真实课程（教师另一门课）验证
        code2 = code + "B"
        c2 = c.post("/courses", json={"name": "另一门课", "code": code2, "description": ""}, headers=th).json()["id"]
        stack.callback(lambda i=c2: c.delete(f"/courses/{i}", headers=th))
        r = c.post("/search", json={"query": "软件过程", "course_id": c2, "top_k": 3}, headers=sh)
        check("学生跨课程检索 → 403", r.status_code == 403, f"HTTP {r.status_code}")

        # ---------- 文件预览的两种鉴权方式 ----------
        docs = c.get("/courses/1/documents", headers=th).json()
        if docs:
            did = docs[0]["id"]
            r = c.get(f"/documents/{did}/file", headers=th)
            check("预览：Header 带 token → 200", r.status_code == 200, f"HTTP {r.status_code}")
            r = c.get(f"/documents/{did}/file")
            check("预览：不带 token → 401", r.status_code == 401, f"HTTP {r.status_code}")
            r = c.get(f"/documents/{did}/file", params={"token": teacher})
            check("预览：?token= → 200", r.status_code == 200, f"HTTP {r.status_code}")

        # ---------- 会话归属 ----------
        # 用一个会被拒答的问题：不调用大模型，速度快，但仍会建会话
        q = {"query": "今天杭州天气怎么样", "course_id": 1}

        r = c.post("/chat", json=q, headers=sh).json()
        s_conv = r["conversation_id"]
        r = c.post("/chat", json=q, headers=th).json()
        t_conv = r["conversation_id"]
        stack.callback(lambda i=t_conv: c.delete(f"/conversations/{i}", headers=th))

        r = c.get(f"/conversations/{t_conv}/messages", headers=sh)
        check("学生看教师会话 → 403", r.status_code == 403, f"HTTP {r.status_code}")

        r = c.get(f"/conversations/{s_conv}/messages", headers=th)
        check("教师看学生会话 → 200", r.status_code == 200, f"HTTP {r.status_code}")

        r = c.delete(f"/conversations/{s_conv}", headers=th)
        check("教师删学生会话 → 403", r.status_code == 403, f"HTTP {r.status_code}")

        r = c.delete(f"/conversations/{s_conv}", headers=sh)
        check("学生删自己会话 → 204", r.status_code == 204, f"HTTP {r.status_code}")

        # ---------- 注册即登录 ----------
        uname = f"stu{int(time.time()) % 100000}"
        r = c.post("/auth/register", json={"username": uname, "password": "pass123456", "role": "student"})
        ok = r.status_code == 201 and "access_token" in r.json()
        check("注册并直接拿到 token", ok, f"username={uname}")
        if ok:
            nh = auth_header(r.json()["access_token"])
            r = c.get("/courses", headers=nh)
            check("新学生课程列表为空", r.status_code == 200 and r.json() == [], f"{r.json()}")

        r = c.post("/auth/register", json={"username": uname, "password": "pass123456", "role": "student"})
        check("重复注册 → 409", r.status_code == 409, f"HTTP {r.status_code}")

        # ---------- 学情监控 ----------
        r = c.get("/courses/1/analytics", headers=th)
        check("教师看学情 → 200", r.status_code == 200, f"HTTP {r.status_code}")
        if r.status_code == 200:
            keys = {k for k in r.json()}
            need = {"student_count", "question_count", "keywords", "recent_questions"}
            check("学情返回字段完整", need <= keys, f"缺={need - keys}")

        r = c.get("/courses/1/analytics", headers=sh)
        check("学生看学情 → 403", r.status_code == 403, f"HTTP {r.status_code}")

        # ---------- 清理 ----------
        # 交给 ExitStack 的回调处理（写在上面各创建点），这里不再手写

    print("-" * 70)
    passed = sum(1 for _, ok, _ in results if ok)
    print(f"结果：{passed}/{len(results)} 通过")


if __name__ == "__main__":
    main()
