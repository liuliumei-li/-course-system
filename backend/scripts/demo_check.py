"""演示前自检：按用户视角把整条链路走一遍，每步打印 PASS / FAIL。

用法（backend 目录，先确保 uvicorn 已启动）：
    python scripts/demo_check.py                # 检查已有数据（不写库）
    python scripts/demo_check.py --upload       # 额外测一次上传+索引（会新增一条文档记录）

设计意图：答辩前 5 分钟跑一次，任何一步 FAIL 都意味着现场会翻车。
特别是"上传后索引"这一段依赖后台线程 + Ollama，最容易在换机器后出问题。
"""

import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

BASE = "http://127.0.0.1:8000/api"
SAMPLE = Path(__file__).resolve().parents[1] / "storage" / "samples" / "第3章-软件需求.pdf"
TIMEOUT = 60.0

results: list[tuple[str, bool, str]] = []


def record(step: str, ok: bool, detail: str = "") -> None:
    results.append((step, ok, detail))
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {step:<22} {detail}")


def main() -> None:
    do_upload = "--upload" in sys.argv

    with httpx.Client(base_url=BASE, timeout=TIMEOUT) as client:
        # ---------- 0. 登录：鉴权上线后，所有业务接口都要 token ----------
        # 用教师账号跑检查：只有教师能看课件、上传、删文档
        try:
            resp = client.post(
                "/auth/login", json={"username": "teacher", "password": "teacher123"}
            )
            token = resp.json()["access_token"]
            client.headers["Authorization"] = f"Bearer {token}"
            record("0 登录", resp.status_code == 200, "teacher")
        except Exception as exc:  # noqa: BLE001
            record("0 登录", False, str(exc)[:60])
            print("\n登录失败，后面的检查没有意义。请先运行 scripts/migrate_auth.py")
            return

        # ---------- 1. 健康检查：库、Ollama、模型配置 ----------
        try:
            health = client.get("/health").json()
            deps = health["dependencies"]
            ok = health["status"] == "ok" and deps.get("database") == "up"
            record(
                "1 健康检查",
                ok,
                f"db={deps.get('database')} ollama={deps.get('ollama')} "
                f"llm={'已配置' if health['config']['llm_configured'] else '未配置'}",
            )
        except Exception as exc:  # noqa: BLE001
            record("1 健康检查", False, f"{type(exc).__name__}: {exc}（uvicorn 起了吗？）")
            finish()
            return

        # ---------- 2. 课程列表 ----------
        courses = client.get("/courses").json()
        record("2 课程列表", len(courses) > 0, f"{len(courses)} 门课程")
        if not courses:
            finish()
            return
        course_id = courses[0]["id"]
        course_name = courses[0]["name"]

        # ---------- 3. 上传（可选） ----------
        if do_upload:
            if not SAMPLE.exists():
                record("3 上传 PDF", False, f"样例文件不存在：{SAMPLE}")
            else:
                started = time.perf_counter()
                with SAMPLE.open("rb") as fh:
                    resp = client.post(
                        f"/courses/{course_id}/documents",
                        files={"file": (SAMPLE.name, fh, "application/pdf")},
                    )
                ok = resp.status_code == 202
                doc = resp.json() if ok else {}
                record(
                    "3 上传 PDF",
                    ok,
                    f"HTTP {resp.status_code} doc#{doc.get('id')} status={doc.get('status')}",
                )
                if ok:
                    check_indexed(client, doc["id"], started)
        else:
            record("3 上传 PDF", True, "跳过（加 --upload 才测）")

        # ---------- 4. 已有文档的索引状态 ----------
        docs = client.get(f"/courses/{course_id}/documents").json()
        indexed = [d for d in docs if d["status"] == "indexed"]
        record(
            "4 索引状态",
            len(indexed) > 0,
            f"{len(indexed)}/{len(docs)} 份已完成索引",
        )

        # ---------- 5. 检索 ----------
        q = "我们为什么还要学软件工程"
        hits = client.post(
            "/search", json={"query": q, "course_id": course_id, "top_k": 3}
        ).json()
        top = hits["hits"][0] if hits["hits"] else None
        record(
            "5 检索",
            top is not None and top["score"] > 0.4,
            f"top1 第{top['page_no']}页 {top['score']:.3f}" if top else "无命中",
        )

        # ---------- 6. 问答（带引用） ----------
        started = time.perf_counter()
        ask = client.post("/chat", json={"query": q, "course_id": course_id}).json()
        cost = time.perf_counter() - started
        record(
            "6 问答",
            bool(ask.get("answer")) and len(ask.get("sources", [])) > 0,
            f"{len(ask.get('sources', []))} 条引用，{cost:.1f}s",
        )

        # ---------- 7. 拒答 ----------
        refuse = client.post(
            "/chat", json={"query": "今天天气怎么样", "course_id": course_id}
        ).json()
        record(
            "7 拒答",
            bool(refuse.get("refused")),
            f"refused={refuse.get('refused')} latency={refuse.get('latency_ms')}ms",
        )

    print(f"\n课程：{course_name}（id={course_id}）")
    finish()


def check_indexed(client: httpx.Client, doc_id: int, started: float) -> None:
    """轮询直到 indexed / failed，最多等 3 分钟。"""
    deadline = time.time() + 180
    while time.time() < deadline:
        doc = client.get(f"/documents/{doc_id}").json()
        if doc["status"] == "indexed":
            record(
                "3.1 索引完成",
                doc["chunk_count"] > 0,
                f"{doc['page_count']} 页 / {doc['chunk_count']} 块，"
                f"{time.time() - started:.1f}s",
            )
            return
        if doc["status"] == "failed":
            record("3.1 索引完成", False, f"failed：{doc['error_msg']}")
            return
        time.sleep(2)
    record("3.1 索引完成", False, "超时 180s 仍未完成")


def finish() -> None:
    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    print("-" * 62)
    print(f"结果：{passed}/{total} 通过")
    if passed != total:
        print("有失败项，先修好再演示。")
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
