"""把仓库自带的演示数据装进 storage/。

演示数据在 `backend/demo_data/`：
  - manifest.json          课件清单和示例会话，用于现场生成 SQLite 数据库
  - vectors.npz + vectors_meta.json   已算好的向量
  - uploads/1/             课件原文件 + 预览 PDF + 视频转写缓存

加载后不用重新上传课件、不用重新跑 embedding，直接就能检索和问答
（向量是随仓库带过来的；本机仍需要 Ollama 来算"问题的向量"）。

用法（在 backend 目录，或 Docker 里）：
    python scripts/load_demo.py
    python scripts/load_demo.py --force     # 覆盖已有数据（会先备份到 storage/.backup-*）

注意：backend 正在运行时会占着 SQLite 文件，先停掉再装（见 README 快速开始）。
"""

import json
import shutil
import sys
from tempfile import TemporaryDirectory
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.clock import utc_now
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import Base, Chunk, Conversation, Course, CourseMember, Document, Message, User
from app.services.rag.prompt import strip_location_prefix
from scripts.migrate_auth import STUDENT, TEACHER
import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

DEMO_DIR = Path(__file__).resolve().parents[1] / "demo_data"


def build_database(path: Path) -> None:
    """只从仓库清单和索引恢复演示内容，不打包本机数据库。"""
    manifest = json.loads((DEMO_DIR / "manifest.json").read_text(encoding="utf-8"))
    meta = json.loads((DEMO_DIR / "vectors_meta.json").read_text(encoding="utf-8"))
    with np.load(DEMO_DIR / "vectors.npz") as data:
        if data["vectors"].shape != (len(meta), get_settings().embedding_dim):
            raise ValueError("演示向量数量或维度与配置不一致")
    chunks = {m["chunk_id"]: m for m in meta}
    if len(chunks) != len(meta) or {m["document_id"] for m in meta} != {
        doc["id"] for doc in manifest["documents"]
    }:
        raise ValueError("演示索引与课件清单不匹配")

    engine = create_engine(f"sqlite:///{path.as_posix()}")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db, db.begin():
            for uid, spec in enumerate((TEACHER, STUDENT), 1):
                db.add(User(id=uid, username=spec["username"], role=spec["role"],
                            display_name=spec["name"], password_hash=hash_password(spec["password"])))
            db.flush()
            db.add(Course(id=1, name="软件工程", code="SE2026", owner_id=1, is_published=True))
            db.flush()
            db.add(CourseMember(user_id=2, course_id=1))
            for doc in manifest["documents"]:
                for raw in (doc["stored_path"], doc["converted_path"]):
                    if raw and not (DEMO_DIR / raw).is_file():
                        raise FileNotFoundError(raw)
                count = sum(m["document_id"] == doc["id"] for m in meta)
                db.add(Document(**doc, course_id=1, file_type=doc["media_type"],
                                status="indexed", chunk_count=count, indexed_at=utc_now()))
            db.add(Conversation(id=1, course_id=1, user_id=2, title="需求工程与需求获取"))
            db.flush()
            for m in meta:
                content = strip_location_prefix(m["text"])
                db.add(Chunk(document_id=m["document_id"], course_id=1, page_no=m["page_no"],
                             location_type=m["location_type"], location_value=m["location_value"],
                             chunk_index=m["chunk_index"], content=content, char_len=len(content)))
            for msg in manifest["messages"]:
                sources = None
                if "citation" in msg:
                    hit = chunks[msg["citation"]]
                    sources = [dict(hit, score=0.0, text=strip_location_prefix(hit["text"])[:300])]
                db.add(Message(conversation_id=1, role=msg["role"], content=msg["content"], sources=sources))
    finally:
        engine.dispose()


def _existing_data(storage: Path) -> bool:
    """storage 里是否已经有"自己的数据"（有课程或账号）。"""
    db = storage / "course_system.db"
    if not db.exists():
        return False
    import sqlite3

    try:
        conn = sqlite3.connect(db)
        n = conn.execute("select count(*) from users").fetchone()[0]
        conn.close()
        return n > 0
    except sqlite3.Error:
        return True


def main() -> None:
    force = "--force" in sys.argv

    if not (DEMO_DIR / "manifest.json").exists():
        print(f"找不到演示数据：{DEMO_DIR}")
        raise SystemExit(1)

    settings = get_settings()
    storage: Path = settings.storage_dir
    storage.mkdir(parents=True, exist_ok=True)

    if _existing_data(storage) and not force:
        print("storage 里已经有数据了，为免覆盖先停下。")
        print("  - 想保留自己的数据：什么都不用做，你本来就不需要演示数据")
        print("  - 确实要覆盖：加 --force（会先把现有数据备份到 storage/.backup-时间戳/）")
        raise SystemExit(1)

    # 覆盖前备份：数据库、向量、上传文件（模型目录很大，不备份）
    if force and _existing_data(storage):
        backup = storage / f".backup-{utc_now():%Y%m%d-%H%M%S}"
        backup.mkdir(parents=True, exist_ok=True)
        for name in ("course_system.db", "vectors.npz", "vectors_meta.json"):
            src = storage / name
            if src.exists():
                shutil.copy2(src, backup / name)
        if (storage / "uploads").exists():
            shutil.copytree(storage / "uploads", backup / "uploads", dirs_exist_ok=True)
        print(f"已备份现有数据到 {backup}")

    # 复制演示数据（uploads 合并复制，不删既有文件）
    with TemporaryDirectory(dir=storage) as temp:
        database = Path(temp) / "course_system.db"
        build_database(database)
        for name in ("vectors.npz", "vectors_meta.json"):
            shutil.copy2(DEMO_DIR / name, storage / name)
        shutil.copytree(DEMO_DIR / "uploads", storage / "uploads", dirs_exist_ok=True)
        database.replace(storage / "course_system.db")

    # 汇报装了什么
    import sqlite3

    conn = sqlite3.connect(storage / "course_system.db")
    course = conn.execute("select name, code from courses").fetchone()
    print(f"演示数据已装载到 {storage}")
    print(f"  课程：{course[0]}（{course[1]}）")
    print(f"  课件：{conn.execute('select count(*) from documents').fetchone()[0]} 份")
    print(f"  知识块：{conn.execute('select count(*) from chunks').fetchone()[0]} 个")
    print(f"  账号：teacher / teacher123（教师）、student / student123（学生）")
    conn.close()
    print("如果后端正在运行，请重启后再使用（它可能还连着旧数据库文件）。")


if __name__ == "__main__":
    main()
